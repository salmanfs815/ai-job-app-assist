"""Deterministic skill extraction (ADR 0007: no LLM cost, ADR 0014: how it matches).

Text is split into words and one- to three-word phrases are looked up in a fixed
dictionary, so a skill is found only as a whole word and the result is explainable.
"""

import re
from collections.abc import Iterator

# Display name -> phrases, lower case. Words are separated by one space; punctuation such as
# "/" and "-" separates words in the text, so "CI/CD" is written "ci cd".
_SKILLS: dict[str, tuple[str, ...]] = {
    # Languages
    "Python": ("python",),
    "Java": ("java",),
    "JavaScript": ("javascript", "ecmascript"),
    "TypeScript": ("typescript",),
    "C#": ("c#",),
    "C++": ("c++",),
    "Go": ("golang",),
    "Kotlin": ("kotlin",),
    "PHP": ("php",),
    "Ruby": ("ruby",),
    "Rust": ("rustlang",),
    "Scala": ("scala",),
    "Swift": ("swiftui",),
    "SQL": ("sql",),
    "Bash": ("bash", "shell scripting"),
    # Frameworks and runtimes
    ".NET": (".net", "dotnet", "asp.net"),
    "Angular": ("angular", "angularjs"),
    "Django": ("django",),
    "FastAPI": ("fastapi",),
    "Flask": ("flask",),
    "Next.js": ("next.js", "nextjs"),
    "Node.js": ("node.js", "nodejs"),
    "Rails": ("ruby on rails", "rails"),
    "React": ("react.js", "reactjs", "react native"),
    "Spring": ("spring boot", "spring framework", "springboot"),
    "Vue": ("vue", "vue.js", "vuejs"),
    # Data and messaging
    "Airflow": ("airflow",),
    "Databricks": ("databricks",),
    "dbt": ("dbt",),
    "DynamoDB": ("dynamodb",),
    "Elasticsearch": ("elasticsearch", "opensearch"),
    "Kafka": ("kafka",),
    "MongoDB": ("mongodb",),
    "MySQL": ("mysql",),
    "PostgreSQL": ("postgresql", "postgres"),
    "RabbitMQ": ("rabbitmq",),
    "Redis": ("redis",),
    "Snowflake": ("snowflake",),
    "Spark": ("apache spark", "pyspark"),
    "SQL Server": ("sql server", "mssql"),
    # Cloud and operations
    "AWS": ("aws", "amazon web services"),
    "Azure": ("azure",),
    "Google Cloud": ("gcp", "google cloud"),
    "Docker": ("docker",),
    "Kubernetes": ("kubernetes", "k8s"),
    "Terraform": ("terraform",),
    "Ansible": ("ansible",),
    "CI/CD": ("ci cd", "cicd", "continuous integration", "continuous delivery"),
    "GitHub Actions": ("github actions",),
    "Jenkins": ("jenkins",),
    "Linux": ("linux",),
    "Observability": ("observability", "opentelemetry"),
    "Datadog": ("datadog",),
    "Grafana": ("grafana",),
    "Prometheus": ("prometheus",),
    # Architecture and practices
    "Event-driven architecture": ("event driven",),
    "GraphQL": ("graphql",),
    "gRPC": ("grpc",),
    "Microservices": ("microservices", "microservice"),
    "REST APIs": ("rest api", "rest apis", "restful"),
    "Webhooks": ("webhooks", "webhook"),
    "OAuth": ("oauth", "oauth2", "openid connect"),
    "Unit testing": ("unit testing", "unit tests", "test driven development", "tdd"),
    "Agile": ("agile", "scrum"),
    # Integration and enterprise platforms
    "MuleSoft": ("mulesoft",),
    "Boomi": ("boomi",),
    "Workato": ("workato",),
    "Salesforce": ("salesforce",),
    "SAP": ("sap",),
    "ServiceNow": ("servicenow",),
    "NetSuite": ("netsuite",),
    # Machine learning
    "Machine learning": ("machine learning",),
    "LLMs": ("llm", "llms", "large language models"),
    "PyTorch": ("pytorch",),
    "TensorFlow": ("tensorflow",),
}

# Skills that are also everyday words count only when capitalised as a name.
_NAMES = {"Go": "Go", "React": "React", "Rust": "Rust", "Spring": "Spring", "Swift": "Swift", "REST": "REST APIs"}
# "Go to market", "Go above and beyond", "Spring 2027": a name-like word that is not the skill.
_NOT_A_NAME_BEFORE = frozenset({"to", "above", "beyond", "the", "further", "ahead", "live", "quickly", "of", "break"})

_BY_PHRASE = {phrase: skill for skill, phrases in _SKILLS.items() for phrase in phrases}
_LONGEST_PHRASE = max(phrase.count(" ") + 1 for phrase in _BY_PHRASE)
_WORD = re.compile(r"\.?[A-Za-z0-9][A-Za-z0-9.+#]*")


def extract_skills(text: str) -> frozenset[str]:
    """The dictionary skills named anywhere in ``text``."""
    return frozenset(_find(text))


def _find(text: str) -> Iterator[str]:
    words = [word.rstrip(".") for word in _WORD.findall(text)]
    lowered = [word.lower() for word in words]
    for index, word in enumerate(words):
        for length in range(1, _LONGEST_PHRASE + 1):
            skill = _BY_PHRASE.get(" ".join(lowered[index : index + length]))
            if skill is not None:
                yield skill
        if word in _NAMES:
            following = lowered[index + 1] if index + 1 < len(lowered) else ""
            if following not in _NOT_A_NAME_BEFORE and not following.isdigit():
                yield _NAMES[word]
