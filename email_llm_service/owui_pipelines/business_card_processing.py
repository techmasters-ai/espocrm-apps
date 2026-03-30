"""

title:Business Development App Pipeline



"""



from typing import List, Union, Generator, Iterator
from schemas import OpenAIChatMessage
import requests
import json
import re
import mimetypes
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse
from pydantic import BaseModel


class Pipeline:

    class Valves(BaseModel):

        OWUI_API_KEY: str
        OLLAMA_BASE_URL: str
        MODEL_NAME: str
        KNOWLEDGE_ID: str
        OWUI_FILE_BASE_URL: str
        OWUI_KNOWLEDGE_BASE_URL: str
        OWUI_CHAT_COMPLETION_BASE_URL: str
        BC_DIR: str
        QUERY: str

    def __init__(self):

        self.name = "Business Card Processing"
        self.valves = self.Valves(

            **{

                "OLLAMA_BASE_URL":  "http://ollama:11434",
                "MODEL_NAME":  "gemma3:4b",
                "OWUI_API_KEY": "api-key",
                "KNOWLEDGE_ID": "knowledge-id",
                "OWUI_FILE_BASE_URL": "http://open-webui:8080/api/v1/files/?process=true",
                "OWUI_KNOWLEDGE_BASE_URL": "http://open-webui:8080/api/v1/knowledge/",
                "OWUI_CHAT_COMPLETION_BASE_URL": "http://open-webui:8080/api/chat/completions",
                "BC_DIR": 'directory-to-store-BCs-and-summaries',
                "QUERY": """Extract the following fields from this business card. If they are not found in the business card just leave them blank. 
                            
                            Company 
                            First Name
                            Last Name
                            Title
                            Office Phone
                            Cell Phone
                            Email Address
                            Address
                            City
                            State
                            Zip Code
                            Company Website

                            Return this data as correctly formatted JSON.

                        """,

            }

        )

    async def on_startup(self):

        # This function is called when the server is started.
        print(f"on_startup:{__name__}")
        pass



    async def on_shutdown(self):

        # This function is called when the server is stopped.
        print(f"on_shutdown:{__name__}")
        pass



    def upload_file(self, file_path):

        headers = {"Authorization": f"Bearer {self.valves.OWUI_API_KEY}", "Accept": "application/json"}
        files = {"file": open(file_path, "rb")}
        response = requests.post(self.valves.OWUI_FILE_BASE_URL, headers=headers, files=files)
        return response.json()

    

    def add_file_to_knowledge(self, knowledge_id, file_id):

        knowledge_url = self.valves.OWUI_KNOWLEDGE_BASE_URL + self.valves.KNOWLEDGE_ID + "/file/add"
        headers = {
            "Authorization": f"Bearer {self.valves.OWUI_API_KEY}",
            "Content-Type": "application/json"
        }

        data = {"file_id": file_id}
        response = requests.post( knowledge_url, headers=headers, json=data)
        return response.json()


    def convert_to_json(self, input_str):

        """

        Converts a raw string representation of a JSON object with escaped characters

        into a valid Python dictionary. Handles common LLM formatting quirks.

        """

        # Step 1: Find JSON object in the string
        match = re.search(r'\{.*\}', input_str, re.DOTALL)
        if not match:

            print("No JSON object found in text.")

            return None

        json_str = match.group(0)


        # Step 2: Escape control characters correctly
        # This ensures that literal "\n" becomes "\\n", preventing decoding errors

        json_str = json_str.replace('\\n', '\\\\n')

        # Step 3: Decode unicode escape sequences
        try:
            json_str = bytes(json_str, "utf-8").decode("unicode_escape")
        except UnicodeDecodeError as e:
            print("Unicode decode error:", e)
            return None



        # Step 4: Load JSON

        try:
            data = json.loads(json_str)
        except json.JSONDecodeError as e:
            print("JSON decode error:", e)
            return None

        return data

    



    def get_company_summary(self, company_url: str) -> str:

        visited = set()
        output = []

        def crawl(url, domain):

            if 'http://' not in url:
                url = 'http://' + url
            if url in visited:
                return
            try: 
                response = requests.get(url, timeout=20)
                if "text/html" not in response.headers.get("Content-Type", ""):
                    return
            except Exception as e:
                return

            visited.add(url)
            soup = BeautifulSoup(response.text, "html.parser")
            output.append(f"URL: {url}\n\n{soup.get_text()}\n\n{'='*80}\n")

            for link in soup.find_all("a", href=True):
                new_url = urljoin(url, link["href"])
                if urlparse(new_url).netloc == domain:
                    crawl(new_url, domain)

        crawl(company_url, urlparse(company_url).netloc)

        return output

    import requests


    def search_company(self, company_name: str, company_city: str, company_state: str) -> str:
        """
        Query Open WebUI's web-enabled API to get a summary of the given company.
        The summary includes company size (employees, revenue), services, customer base, and an overview.
        """
        # Prepare the prompt asking for specific company info
        user_query = (f""" I'm looking for information about {company_name} located in {company_city}, {company_state}. 
                            Please provide a detailed overview of the company including, 
                            the company's size in terms of number of people and revenue, 
                            its capabilities and services, its existing customer base, 
                            include any special designations and certifications,
                            and any recent Government contracts they have been awarded.
                            Only respond with information from the provided context.
                        """)

        headers = {
            "Authorization": f"Bearer {self.valves.OWUI_API_KEY}",
            "Content-Type": "application/json"
        }
        data = {
            "model": self.valves.MODEL_NAME,
            "messages": [{"role": "user", "content": user_query}],
            "features": {"web_search": True},
            "stream": False  # get the complete response in one go (non-streaming)
        }
        
        response = requests.post(self.valves.OWUI_CHAT_COMPLETION_BASE_URL, headers=headers, json=data)
        response.raise_for_status()  # raise an error if the request failed
        
        # Parse the JSON response to extract the assistant's answer
        result = response.json()
        summary_text = result["choices"][0]["message"]["content"]
        return summary_text 

    def pipe(

        self, user_message: str, model_id: str, messages: List[dict], body: dict
    ) -> Union[str, Generator, Iterator]:

        # This is where you can add your custom pipelines like RAG.
        print(f"pipe:{__name__}")

        try:
            body['messages'][0]['content'][0]['text'] = self.valves.QUERY
        except:
            pass
        try:

            r = requests.post(
                url=f"{self.valves.OLLAMA_BASE_URL}/v1/chat/completions",
                json={**body, "model": self.valves.MODEL_NAME, 'stream': False}
            )

            r.raise_for_status()
            response_text = r.json()['choices'][0]['message']['content']
            response_json = self.convert_to_json(response_text)

        except Exception as e:
            return f"Error: {e}"

        if 'Company' in response_json.keys():
            try:
                print(' Add Business Card JSON to Knowledge...')
                filename = response_json['Company'] + '_' + response_json['First Name'] + '_' + response_json['Last Name'] + '.json'
                filename = filename.replace(" ", "_").replace(",", "_").replace(".", "_") 
                json_path = self.valves.BC_DIR + filename
                with open(json_path, 'w', encoding='utf-8') as f:
                    json.dump(response_json, f, indent=2, ensure_ascii=False)
                response = self.upload_file(json_path)
                file_id = response['id']
                response = self.add_file_to_knowledge(self.valves.KNOWLEDGE_ID, file_id)
            except Exception as e:
                print( f"Error: {e}")

            try:
                print(' Add Business Card Narrative to Knowledge...')
                filename = response_json['Company'] + '_Narrative_' + response_json['First Name'] + '_' + response_json['Last Name'] + '.txt'
                filename = filename.replace(" ", "_").replace(",", "_").replace(".", "_") 

                narrative_path = self.valves.BC_DIR + filename
                narrative = response_json['First Name'] + ' ' + response_json['Last Name'] + ' works at ' + response_json['Company'] + ' as the ' + response_json['Title'] + '. '
                narrative += response_json['Company'] + ' is based in the ' + response_json['City'] + ', ' + response_json['State'] + ' area. '
                narrative += response_json['First Name'] + ' ' + response_json['Last Name'] + "'s office phone is " + response_json['Office Phone'] + ' and cell phone is ' + response_json['Cell Phone'] + '. '
                narrative += response_json['First Name'] + ' ' + response_json['Last Name'] + "'s email address is " + response_json['Email Address'] + '. '
                narrative += response_json['Company'] + "'s address is " + response_json['Address'] + response_json['City'] + ', ' + response_json['State'] + ' ' + response_json['Zip Code'] + '. '

                with open(narrative_path, 'w', encoding='utf-8') as f:
                    json.dump(narrative, f, indent=2, ensure_ascii=False)
                response = self.upload_file(narrative_path,)
                file_id = response['id']
                response = self.add_file_to_knowledge(self.valves.KNOWLEDGE_ID, file_id)
            except Exception as e:
                print( f"Error: {e}")

            try:
                print('Add Company Website Summary to Knowledge...')
                company_summary = self.get_company_summary(response_json['Company Website'])
                filename = response_json['Company'] + '_Summary_' + response_json['First Name'] + '_' + response_json['Last Name'] + '.txt'
                filename = filename.replace(" ", "_").replace(",", "_").replace(".", "_")
                company_summary_path = self.valves.BC_DIR + filename
                with open(company_summary_path, "w", encoding="utf-8") as f:
                    f.writelines(company_summary)
                response = self.upload_file(company_summary_path)
                file_id = response['id']
                response = self.add_file_to_knowledge(self.valves.KNOWLEDGE_ID, file_id)
            except Exception as e:
                print( f"Error: {e}")

            try:
                print('Search Company and Add to Knowledge...')
                company_search_findings = self.search_company(response_json['Company'], response_json['City'], response_json['State'])
                filename = response_json['Company'] + '_Search_' + response_json['First Name'] + '_' + response_json['Last Name'] + '.txt'
                filename = filename.replace(" ", "_").replace(",", "_").replace(".", "_")
                company_search_path = self.valves.BC_DIR + filename
                with open(company_search_path, "w", encoding="utf-8") as f:
                    f.writelines(company_search_findings)
                response = self.upload_file(company_search_path)
                file_id = response['id']
                response = self.add_file_to_knowledge(self.valves.KNOWLEDGE_ID, file_id)
            except Exception as e:
                print( f"Error: {e}")

        return response_text
