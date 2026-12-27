from __future__ import annotations

_GROUPS = (
    # Languages. Words that are also ordinary English ("go", "rust", "swift", "r")
    # are matched case-sensitively in find_skills instead.
    "python, java, javascript, typescript, c++, c#, .net, php, ruby, scala, kotlin, perl, elixir, "
    "erlang, haskell, clojure, cobol, abap, apex, matlab, solidity, objective-c, vba, powershell, "
    "bash, sql",
    # Frameworks
    "fastapi, django, django rest framework, flask, celery, nestjs, express.js, node.js, gin, "
    "spring boot, hibernate, laravel, symfony, ruby on rails, asp.net, react, react native, angular, "
    "vue.js, svelte, next.js, redux, jquery, html, css, tailwind, flutter, graphql, grpc, rest api, "
    "websockets, microservices",
    # Data
    "postgresql, pgvector, mysql, mongodb, redis, sqlite, oracle, sql server, dynamodb, cassandra, "
    "elasticsearch, opensearch, neo4j, snowflake, bigquery, redshift, databricks, clickhouse, dbt, "
    "airflow, spark, hadoop, flink, kafka, rabbitmq, etl",
    # Cloud and operations
    "aws, azure, google cloud, docker, kubernetes, helm, terraform, ansible, pulumi, jenkins, "
    "github actions, gitlab ci, ci/cd, argocd, linux, nginx, prometheus, grafana, loki, "
    "opentelemetry, datadog, sentry, splunk, devops",
    # AI
    "machine learning, deep learning, pytorch, tensorflow, scikit-learn, pandas, numpy, "
    "computer vision, nlp, llm, rag, langchain, langgraph, model context protocol, mlops, "
    "prompt engineering, generative ai, cuda",
    # Testing
    "pytest, selenium, cypress, playwright, appium, cucumber, junit, tdd",
    # Enterprise platforms and other specialties
    "salesforce, servicenow, sap, sharepoint, power bi, tableau, looker, dynamics 365, "
    "power apps, vmware, cisco, active directory, siem, penetration testing, verilog, fpga, "
    "unreal engine, figma",
    # Practices
    "git, jira, scrum, agile, clean architecture",
)

# Technologies recognized in posting prose, in the canonical spelling produced by
# ``normalize_skill``. Curated reference data like SKILL_ALIASES, not a tunable.
SKILL_VOCABULARY: frozenset[str] = frozenset(
    term.strip() for group in _GROUPS for term in group.split(",")
)
