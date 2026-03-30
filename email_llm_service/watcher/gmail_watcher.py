import os, time, imaplib, email, redis
from email.header import decode_header
from pathlib import Path

EMAIL = os.environ['EMAIL_ADDRESS']
PASSWORD = os.environ['EMAIL_APP_PASSWORD']
REDIS_STREAM = 'incoming_emails'

def connect_imap():
    imap = imaplib.IMAP4_SSL("imap.gmail.com")
    imap.login(EMAIL, PASSWORD)
    return imap

def get_redis():
    return redis.Redis.from_url(os.environ['REDIS_URL'])

def clean_filename(text):
    return "".join(c if c.isalnum() else "_" for c in text)

def fetch_and_push(imap, redis_client):
    imap.select("INBOX")
    status, messages = imap.search(None, 'UNSEEN')
    for num in messages[0].split():
        _, msg_data = imap.fetch(num, "(RFC822)")
        msg = email.message_from_bytes(msg_data[0][1])
        subject = decode_header(msg["Subject"])[0][0]
        subject = subject.decode() if isinstance(subject, bytes) else subject
        sender = msg.get("From")
        body = ""
        html_body = ""
        attachments = []
        folder = Path("/tmp/email_images")
        folder.mkdir(parents=True, exist_ok=True)

        if msg.is_multipart():
            for part in msg.walk():
                content_disposition = str(part.get("Content-Disposition", ""))
                content_type = part.get_content_type()
                content_id = part.get("Content-ID", "").strip("<>")

                if content_type == "text/plain" and "attachment" not in content_disposition:
                    body = part.get_payload(decode=True).decode(errors='ignore')
                elif content_type == "text/html":
                    html_body = part.get_payload(decode=True).decode(errors='ignore')
                elif content_type.startswith("image/"):
                    filename = part.get_filename()
                    if not filename:
                        ext = content_type.split("/")[-1]
                        filename = f"inline_image_{content_id or int(time.time())}.{ext}"
                    path = folder / filename
                    with open(path, "wb") as f:
                        f.write(part.get_payload(decode=True))
                    attachments.append(str(path))
                    if content_id and html_body:
                        html_body = html_body.replace(f"cid:{content_id}", f"file://{path}")
                elif "attachment" in content_disposition:
                    filename = part.get_filename()
                    if filename:
                        #safe_name = clean_filename(filename)
                        path = folder / filename
                        with open(path, "wb") as f:
                            f.write(part.get_payload(decode=True))
                        attachments.append(str(path))

        else:
            body = msg.get_payload(decode=True).decode(errors='ignore')

        redis_client.xadd(REDIS_STREAM, {
            'from': sender,
            'subject': subject,
            'body': body,
            'html_body': html_body,
            'attachments': ",".join(attachments),
            'email_uid': num.decode()
        })

if __name__ == '__main__':
    print('Starting Watcher...')
    redis_client = get_redis()
    imap = connect_imap()
    while True:
        fetch_and_push(imap, redis_client)
        time.sleep(10)



