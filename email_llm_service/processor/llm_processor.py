import os, json, requests, time, redis
from dotenv import load_dotenv
from PIL import Image, ImageOps
import imaplib
import base64
import mimetypes
import re

SOURCE_STREAM = 'incoming_emails'
DEST_STREAM = 'processed_emails'
GROUP = 'processor_group'
CONSUMER = 'processor_1'


def get_redis():
    return redis.Redis.from_url(os.environ['REDIS_URL'])

def clean_your_string(text_str):
    results = []
    # Split response into lines and process each 'data: ' line
    for line in text_str.splitlines():
        line = line.strip()
        if line.startswith('data: ') and line != 'data: [DONE]':
            try:
                json_str = line.replace('data: ', '', 1)
                parsed = json.loads(json_str)
                content = parsed['choices'][0]['delta'].get('content')
                if content:
                    results.append(content)
            except json.JSONDecodeError as e:
                print(f"Failed to decode line: {line}\nError: {e}")
    
    # Join content parts and strip markdown formatting
    full_content = ''.join(results)
    content = re.sub(r'^```json\n|```$', '', full_content.strip(), flags=re.MULTILINE)

    return content

def create_image_data(image_path: str):
    """
    Prepares a structured API payload including a base64-encoded image.

    Args:
        image_path (str): Path to the image file.

    Returns:
        dict: Two required fields to construct payload.
    """
    # Determine the MIME type
    mime_type, _ = mimetypes.guess_type(image_path)
    if not mime_type:
        raise ValueError("Unsupported or unknown file type")

    # Read and encode the image in base64
    with open(image_path, "rb") as image_file:
        encoded_image = base64.b64encode(image_file.read()).decode('utf-8')
        
    return {'mime_type': mime_type, 'encoded_image': encoded_image}

def rescale_image_if_needed(image_path, max_dim=2048):
    """
    Rescales the image at `image_path` if either dimension exceeds `max_dim`.
    Maintains aspect ratio and orientation, and overwrites the original file.

    :param image_path: Path to the image file
    :param max_dim: Maximum allowed width or height in pixels (default: 2048)
    """
    try:
        with Image.open(image_path) as img:
            # Correct orientation using EXIF data
            img = ImageOps.exif_transpose(img)
            width, height = img.size

            # Check if rescaling is needed
            if width <= max_dim and height <= max_dim:
                print("No rescaling needed.")
                return

            # Compute scaling factor
            scale_factor = min(max_dim / width, max_dim / height)
            new_size = (int(width * scale_factor), int(height * scale_factor))

            # Resize image
            img = img.resize(new_size, Image.LANCZOS)

            # Save back to original file, preserving format
            img.save(image_path)
            print(f"Image rescaled to {new_size[0]}x{new_size[1]} and saved at {image_path}")

    except Exception as e:
        print(f"Error processing image: {e}")

def create_text_only_payload(prompt, model):

    # Define the request body (JSON payload)
    payload = {
        "model": model ,
        "messages": [{"role": "user", "content": prompt}]
        }
    return payload

def create_text_and_image_payload(prompt, image_path, model):
    image_data_dict = create_image_data(image_path)
    # Define the request body (JSON payload)
    payload = {
                "model": model,
                "messages": [
                    {
                    "role": "user",
                    "content": [
                        {
                        "type": "text",
                        "text": prompt
                        },
                        {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:{image_data_dict['mime_type']};base64,{image_data_dict['encoded_image']}"
                        }
                        }
                    ]
                }
            ]
        } 
    return payload

def call_llm(payload, owui_user_api_key):
    OWUI_BASE_URL = os.getenv("OWUI_BASE_URL")

    # Define the API endpoint and the JWT btoken
    url = f"{OWUI_BASE_URL}/api/chat/completions"

    # Define the request headers
    headers = {
        "Authorization": f"Bearer {owui_user_api_key}",
        "Content-Type": "application/json"
    }

    # Send the POST request
    resp = requests.post(url, headers=headers, json=payload)
    try:
        content = resp.json()['choices'][0]['message']['content']
    except:
        content = clean_your_string(resp.text)

    return content


def delete_email_by_uid(uid):
    EMAIL = os.getenv("EMAIL_ADDRESS")
    PASSWORD = os.getenv("EMAIL_APP_PASSWORD")

    imap = imaplib.IMAP4_SSL("imap.gmail.com")
    imap.login(EMAIL, PASSWORD)
    imap.select("inbox")
    imap.uid('STORE', uid, '+FLAGS', '(\Deleted)')
    imap.expunge()
    imap.logout()
    print(f"Deleted email UID: {uid}")

redis_client = get_redis()


# Create the consumer group if it doesn't exist
try:
    redis_client.xgroup_create(SOURCE_STREAM, GROUP, id='0', mkstream=True)
except redis.exceptions.ResponseError:
    pass

def llm_processor():
    while True:
       messages = redis_client.xreadgroup(GROUP, CONSUMER, {SOURCE_STREAM: '>'}, count=1, block=5000)
       for stream_name, entries in messages:
           for msg_id, data in entries:
               print("")
               print("Processing:", data)
               sender = data[b'from'].decode()
               subject = data[b'subject'].decode()
               body = data[b'body'].decode()
               html_body = data[b'html_body'].decode()
               attachments = data.get(b'attachments', b'').decode().split(',')
               uid = data.get(b'email_uid', b'').decode()

               ### Routing Logic ##########################################################################################
               ## Need to replace with routing micro-service
               # Query user API using sender info above
               
               print('query ', body)
               print('attachments: ', attachments)

               OWUI_USER_API_KEY= os.getenv("OWUI_API_KEY")

               if ('business' in subject.lower()) or ('bd' in subject.lower()) or ('business development' in subject.lower()):
                    if len(attachments[0]) >=3: # first element of the attachment list is a full path, which means the email has attachement (for prototype we assume this attachment is always an image)
                        llm_response = ''
                        for attachment_path in attachments:
                            if (".png" in attachment_path.lower()) or (".jpg" in attachment_path.lower()) or (".jpeg" in attachment_path.lower()):
                                print('Checking if the Attachment is an Image of a Business Card...')
                                image_path = attachment_path
                                rescale_image_if_needed(image_path)
                                base_model = os.getenv("MODEL_NAME")
                                bc_check_query = """Is this an image of a business card? At a minimum, as business card has a company name, a point
                                                    of contact, a phone number, and an email address. Only respond with 'yes' or 'no'. Provide a short 
                                                    explanation of your choice.
                                                """
                                image_payload = create_text_and_image_payload(bc_check_query, image_path, base_model)
                                llm_decision_response = call_llm(image_payload, OWUI_USER_API_KEY)
                                print('Image LLM Decision RESPONSE: ', llm_decision_response )
                                if 'yes' in llm_decision_response .lower():
                                    print('Using Business Card Processing...')
                                    BUSINESS_CARD_PROCESSING_MODEL_NAME = os.getenv("BC_MODEL_NAME")
                                    image_payload = create_text_and_image_payload(body, image_path, BUSINESS_CARD_PROCESSING_MODEL_NAME)
                                    llm_response = call_llm(image_payload, OWUI_USER_API_KEY)
                                else:
                                    print('Using Business Development Assistant....')
                                    BUSINESS_DEVELOPMENT_ASSISTANT_MODEL_NAME = os.getenv("BD_MODEL_NAME")
                                    image_payload = create_text_and_image_payload(body, image_path, BUSINESS_DEVELOPMENT_ASSISTANT_MODEL_NAME)
                                    llm_response += call_llm(image_payload, OWUI_USER_API_KEY) + ', '
                            else:
                                llm_response = "We can not process the attachment: " + attachment_path

                    else:
                        print('Using Business Development Assistant....')
                        BUSINESS_DEVELOPMENT_ASSISTANT_MODEL_NAME = os.getenv("BD_MODEL_NAME")
                        text_only_payload = create_text_only_payload(body, BUSINESS_DEVELOPMENT_ASSISTANT_MODEL_NAME)
                        llm_response = call_llm(text_only_payload, OWUI_USER_API_KEY)

               else:
                    if len(attachments[0]) >=3: # first element of the attachment list is a full path, which means the email has attachement (for prototype we assume this attachment is always an image)
                        llm_response = ''
                        for attachment_path in attachments:
                            if (".png" in attachment_path.lower()) or (".jpg" in attachment_path.lower()) or (".jpeg" in attachment_path.lower()):
                                image_path = attachment_path
                                rescale_image_if_needed(image_path)
                                print('Using Base Model for General Text/Image Query...')
                                base_model = os.getenv("MODEL_NAME")
                                image_payload = create_text_and_image_payload(body, image_path, base_model)
                                llm_response += call_llm(image_payload, OWUI_USER_API_KEY) + ', '
                            else:
                                llm_response = "We can not process the attachment: " + attachment_path

                    else:
                        print('Using Base Model for General Text Only Query...')
                        base_model = os.getenv("MODEL_NAME")
                        text_only_payload = create_text_only_payload(body, base_model)
                        llm_response = call_llm(text_only_payload, OWUI_USER_API_KEY)


               redis_client.xadd(DEST_STREAM, {
                    'to': sender,
                    'subject': f"Re: {subject}",
                    'body': llm_response,
                    'attachments': ",".join(attachments),
                    'email_uid': uid
               })
                
               #################################################################################################################
               redis_client.xack(SOURCE_STREAM, GROUP, msg_id)

               delete_email_by_uid(uid)

if __name__ == '__main__':
    print('Starting LLM Processor...')
    llm_processor()