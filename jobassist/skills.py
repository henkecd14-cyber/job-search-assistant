"""Tool/skill taxonomy used to tag job descriptions and compare them with the owner's profile.

status: HAVE = shown in resume or her RAG prototype/AIS builds; PARTIAL = some exposure; GAP = not yet.
Patterns are case-insensitive regexes matched on word boundaries.
"""
import re

# canonical: (status, group, [patterns])
TAXONOMY = {
    "LLMs / GenAI":            ("HAVE", "ai", [r"llms?", r"large language models?", r"gen(?:erative)?[ -]?ai", r"genai", r"foundation models?"]),
    "OpenAI / GPT":            ("HAVE", "ai", [r"openai", r"gpt-?4o?", r"gpt-?5", r"chatgpt"]),
    "Claude / Anthropic":      ("HAVE", "ai", [r"claude", r"anthropic"]),
    "Gemini":                  ("HAVE", "ai", [r"gemini"]),
    "RAG":                     ("HAVE", "ai", [r"rag", r"retrieval[- ]augmented"]),
    "Agentic / multi-agent":   ("HAVE", "ai", [r"agentic", r"multi-?agent", r"ai agents?", r"autonomous agents?", r"agent orchestration"]),
    "LangGraph":               ("HAVE", "ai", [r"langgraph"]),
    "LangChain":               ("HAVE", "ai", [r"langchain"]),
    "MCP":                     ("HAVE", "ai", [r"mcp", r"model context protocol"]),
    "Prompt / context eng.":   ("HAVE", "ai", [r"prompt engineering", r"context engineering", r"prompt design"]),
    "Evals":                   ("HAVE", "ai", [r"evals?", r"evaluation (?:frameworks?|harness|pipelines?)", r"llm[- ]as[- ]a?[- ]?judge"]),
    "Guardrails":              ("HAVE", "ai", [r"guardrails?", r"responsible ai", r"hallucination"]),
    "Human-in-the-loop":       ("HAVE", "ai", [r"human[- ]in[- ]the[- ]loop", r"hitl"]),
    "Vector DBs":              ("PARTIAL", "ai", [r"vector (?:db|database|store|search)s?", r"pgvector", r"pinecone", r"weaviate", r"qdrant", r"milvus", r"chroma(?:db)?", r"faiss", r"embeddings?"]),
    "Vision-LLM / OCR":        ("HAVE", "ai", [r"ocr", r"document (?:ai|extraction|intelligence)", r"vision[- ]llm", r"multimodal"]),
    "LangSmith / observability": ("GAP", "ai", [r"langsmith", r"langfuse", r"arize", r"llm observability", r"tracing"]),
    "Knowledge graphs / Neo4j": ("GAP", "ai", [r"knowledge graphs?", r"neo4j", r"graph ?rag", r"graph databases?"]),
    "Fine-tuning / ML training": ("GAP", "ai", [r"fine[- ]tun(?:e|ing)", r"lora", r"rlhf", r"model training", r"pytorch", r"tensorflow", r"hugging ?face"]),
    "MLOps":                   ("GAP", "ai", [r"mlops", r"llmops", r"mlflow", r"sagemaker", r"model deployment"]),
    "Salesforce Agentforce":   ("GAP", "ai", [r"agentforce", r"einstein"]),
    "Python":                  ("HAVE", "eng", [r"python", r"asyncio", r"pandas"]),
    "TypeScript / Node":       ("PARTIAL", "eng", [r"typescript", r"node\.?js", r"javascript"]),
    "React / Next.js":         ("PARTIAL", "eng", [r"react", r"next\.?js"]),
    "FastAPI":                 ("HAVE", "eng", [r"fastapi"]),
    "REST APIs / microservices": ("HAVE", "eng", [r"rest(?:ful)? apis?", r"apis?", r"microservices?", r"webhooks?"]),
    "SQL / Postgres":          ("HAVE", "eng", [r"sql", r"postgres(?:ql)?", r"supabase", r"ssrs"]),
    "Playwright / RPA":        ("HAVE", "eng", [r"playwright", r"selenium", r"rpa", r"browser automation", r"uipath"]),
    "ETL / data pipelines":    ("HAVE", "eng", [r"etl", r"elt", r"data pipelines?", r"data migrations?", r"data conversions?"]),
    "Data platforms (Spark/Snowflake/Databricks)": ("GAP", "eng", [r"spark", r"pyspark", r"snowflake", r"databricks", r"airflow", r"dbt", r"kafka"]),
    "Java / C# / Go":          ("GAP", "eng", [r"java(?!script)", r"c#", r"\.net", r"golang", r"go lang"]),
    "AWS":                     ("GAP", "cloud", [r"aws", r"amazon web services", r"lambda", r"bedrock", r"s3", r"ec2"]),
    "Azure":                   ("GAP", "cloud", [r"azure", r"copilot studio", r"azure openai"]),
    "GCP":                     ("PARTIAL", "cloud", [r"gcp", r"google cloud", r"vertex(?: ai)?"]),
    "Docker / Kubernetes":     ("GAP", "cloud", [r"docker", r"kubernetes", r"k8s", r"containers?"]),
    "CI/CD":                   ("GAP", "cloud", [r"ci/?cd", r"github actions", r"jenkins", r"gitlab ci", r"devops"]),
    "Terraform / IaC":         ("GAP", "cloud", [r"terraform", r"infrastructure as code", r"iac", r"cloudformation", r"bicep"]),
    "Vercel":                  ("HAVE", "cloud", [r"vercel"]),
    "Security / compliance":   ("PARTIAL", "cloud", [r"soc ?2", r"hipaa", r"pii", r"compliance", r"security", r"governance"]),
    "Advent Geneva":           ("HAVE", "fin", [r"geneva", r"advent geneva", r"ss&c geneva"]),
    "Advent APX / Axys":       ("HAVE", "fin", [r"apx", r"axys", r"advent"]),
    "Addepar":                 ("HAVE", "fin", [r"addepar"]),
    "SS&C":                    ("HAVE", "fin", [r"ss&c", r"ssc"]),
    "Portfolio / fund accounting": ("HAVE", "fin", [r"portfolio accounting", r"fund accounting", r"reconciliations?", r"hedge funds?", r"asset management", r"investment accounting", r"wealth management"]),
    "Salesforce CRM":          ("HAVE", "fin", [r"salesforce", r"crm"]),
    "Bloomberg":               ("HAVE", "fin", [r"bloomberg"]),
}

_COMPILED = {k: re.compile(r"(?<![\w-])(?:" + "|".join(p) + r")(?![\w-])", re.I) for k, (_, _, p) in TAXONOMY.items()}


def extract_skills(text):
    """Return {skill: first matched snippet} for every taxonomy skill found in text."""
    out = {}
    for skill, rx in _COMPILED.items():
        m = rx.search(text or "")
        if m:
            a, b = max(0, m.start() - 70), min(len(text), m.end() + 70)
            out[skill] = re.sub(r"\s+", " ", text[a:b]).strip()
    # "Advent" alone is weak evidence; keep APX/Axys only if not just the word in "Advent Geneva"
    if "Advent APX / Axys" in out and not re.search(r"\b(apx|axys)\b", text, re.I):
        out.pop("Advent APX / Axys")
    if "SS&C" in out and not re.search(r"ss&c", text, re.I):
        out.pop("SS&C")
    return out


def status(skill):
    return TAXONOMY[skill][0]


# Display metadata for the Skill Gap Matrix (category + a short primary action).
# Counts always come from the database; these labels are only the taxonomy map.
SKILL_MATRIX = {
    "AWS": ("Cloud Infrastructure", "Priority bridge project"),
    "Azure": ("Cloud Infrastructure", "Secondary cloud plan"),
    "GCP": ("Cloud Infrastructure", "Document existing GCP work"),
    "CI/CD": ("DevOps", "Pipeline tooling review"),
    "Terraform / IaC": ("DevOps", "One-service IaC starter"),
    "Docker / Kubernetes": ("Containerization", "Deployment verification"),
    "LangSmith / observability": ("LLM Ops", "Add evaluation project"),
    "MLOps": ("LLM Ops", "Ship-and-evaluate write-up"),
    "Fine-tuning / ML training": ("ML Training", "Clarify applied vs. training"),
    "Knowledge graphs / Neo4j": ("Data Architecture", "Graph RAG architecture"),
    "Data platforms (Spark/Snowflake/Databricks)": ("Data Architecture", "Map ETL/SQL story"),
    "Vector DBs": ("Data Architecture", "Name pgvector work clearly"),
    "Java / C# / Go": ("Backend Languages", "Lean on Python; note the gap"),
    "Salesforce Agentforce": ("CRM AI", "Only pursue if the role is a must"),
    "TypeScript / Node": ("Engineering", "Point to existing Next.js work"),
    "React / Next.js": ("Engineering", "Point to existing UI work"),
    "Security / compliance": ("Security", "Map SOC 2 / PII stories you have"),
}
GROUP_CATEGORY = {"ai": "LLM Ops", "cloud": "Cloud Infrastructure", "eng": "Engineering", "fin": "Fintech Systems"}


def matrix_meta(skill: str) -> tuple[str, str]:
    """Return (category, primary_action) for a taxonomy skill."""
    if skill in SKILL_MATRIX:
        return SKILL_MATRIX[skill]
    group = TAXONOMY.get(skill, (None, "eng"))[1]
    return (GROUP_CATEGORY.get(group, "Engineering"), "Short visible project to close the gap")
