import os, time, redis, smtplib, imaplib
from email.message import EmailMessage

EMAIL = os.environ['EMAIL_ADDRESS']
PASSWORD = os.environ['EMAIL_APP_PASSWORD']
STREAM = 'processed_emails'
GROUP = 'responder_group'
CONSUMER = 'responder_1'

def get_redis():
    return redis.Redis.from_url(os.environ['REDIS_URL'])

def send_email(to, subject, body, attachments):
    msg = EmailMessage()
    msg['From'] = EMAIL
    msg['To'] = to
    msg['Subject'] = subject
    msg.set_content(body)

    for path in attachments:
        if not path.strip():
            continue
        try:
            with open(path, 'rb') as f:
                data = f.read()
                msg.add_attachment(data, maintype='image', subtype='jpeg', filename=os.path.basename(path))
        except Exception as e:
            print(f"Attachment error: {e}")

    with smtplib.SMTP_SSL('smtp.gmail.com', 465) as smtp:
        smtp.login(EMAIL, PASSWORD)
        smtp.send_message(msg)

def delete_email_by_uid(uid):
    imap = imaplib.IMAP4_SSL("imap.gmail.com")
    imap.login(EMAIL, PASSWORD)
    imap.select("INBOX")
    imap.uid("STORE", uid, '+FLAGS', '(\\Deleted)')
    imap.expunge()
    imap.logout()

def respond():
    redis_client = get_redis()

    try:
        redis_client.xgroup_create(STREAM, GROUP, id='0', mkstream=True)
    except redis.exceptions.ResponseError:
        pass

    while True:
        msgs = redis_client.xreadgroup(GROUP, CONSUMER, {STREAM: '>'}, count=1, block=5000)
        for stream, entries in msgs:
            for msg_id, data in entries:
                to = data[b'to'].decode()
                subject = data[b'subject'].decode()
                body = data[b'body'].decode()
                attachments = data.get(b'attachments', b'').decode().split(',')
                uid = data.get(b'email_uid', b'').decode()

                send_email(to, subject, body, attachments)
                delete_email_by_uid(uid)
                redis_client.xack(STREAM, GROUP, msg_id)

if __name__ == '__main__':
    print('Starting Responder...')
    respond()
