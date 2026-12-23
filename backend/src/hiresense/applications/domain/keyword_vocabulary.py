from __future__ import annotations

# Terms looked for in a posting when no skills were extracted from it (no LLM
# key, or extraction failed). Curated reference data like SKILL_ALIASES, not
# configuration. Words that are also everyday English ("go", "rest", "spring",
# "excel", "express") are left out: a false "missing keyword" costs more trust
# than a skipped one.
KEYWORD_VOCABULARY: tuple[str, ...] = (
    # languages
    "python", "javascript", "typescript", "java", "kotlin", "golang", "ruby", "php", "scala",
    "c++", "c#", "objective-c", "sql", "bash", "powershell", "elixir", "haskell", "matlab",
    # frameworks
    "react", "angular", "vue.js", "next.js", "node.js", "nestjs", "svelte", "django", "flask",
    "fastapi", "spring boot", "ruby on rails", "laravel", ".net", "asp.net", "react native",
    "flutter", "graphql", "grpc", "rest api", "microservices", "tailwind", "html", "css",
    # data
    "postgresql", "mysql", "mongodb", "redis", "elasticsearch", "dynamodb", "cassandra",
    "snowflake", "bigquery", "redshift", "databricks", "kafka", "rabbitmq", "airflow", "dbt",
    "hadoop", "pandas", "numpy", "tableau", "power bi", "looker", "etl", "data modeling",
    # ml
    "machine learning", "deep learning", "pytorch", "tensorflow", "scikit-learn", "nlp",
    "computer vision", "langchain", "mlops", "llm",
    # platform
    "aws", "azure", "google cloud", "docker", "kubernetes", "terraform", "ansible", "jenkins",
    "github actions", "gitlab", "ci/cd", "linux", "prometheus", "grafana", "datadog",
    "observability", "devops",
    # quality & ways of working
    "unit testing", "tdd", "selenium", "cypress", "playwright", "pytest", "agile", "scrum",
    "kanban", "jira", "accessibility", "oauth",
    # design, product, business
    "figma", "photoshop", "illustrator", "user research", "a/b testing", "google analytics",
    "seo", "salesforce", "hubspot", "sap", "stakeholder management", "project management",
    "product management", "roadmap", "budgeting", "forecasting", "copywriting",
)  # fmt: skip
