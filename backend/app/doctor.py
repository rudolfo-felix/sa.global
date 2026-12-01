from . import config
from .db import operational_db, connect

def main(online=False):
    missing=[name for name,value in {"AZURE_API_BASE":config.AZURE_API_BASE,"AZURE_API_KEY":config.AZURE_API_KEY,"CHAT_DEPLOYMENT":config.CHAT_DEPLOYMENT,"EMBEDDING_DEPLOYMENT":config.EMBEDDING_DEPLOYMENT}.items() if not value]
    path=operational_db(); db=connect(); integrity=db.execute("PRAGMA integrity_check").fetchone()[0]; db.close()
    print(f"Database: {path}\nIntegrity: {integrity}")
    if missing: print("Missing configuration: "+", ".join(missing))
    if online and not missing:
        from openai import AzureOpenAI
        client=AzureOpenAI(api_key=config.AZURE_API_KEY,azure_endpoint=config.AZURE_API_BASE,api_version=config.AZURE_API_VERSION)
        client.chat.completions.create(model=config.CHAT_DEPLOYMENT,messages=[{"role":"user","content":"Reply OK"}],max_tokens=2)
        client.embeddings.create(model=config.EMBEDDING_DEPLOYMENT,input=["health check"])
        print("Azure deployments: reachable")

if __name__=="__main__":
    import sys;main("--online" in sys.argv)
