"""
Skill Gap Learning Roadmap Service
Generates personalized, structured learning roadmaps with curated resources,
hands-on milestone projects, estimated timeframes, and ready-to-use resume bullet templates
for any skills missing from a candidate's resume relative to target positions.
"""

from typing import List, Dict, Any, Optional
import re
import urllib.parse

# Comprehensive Curated Resource & Project Knowledge Base
SKILL_RESOURCE_CATALOG: Dict[str, Dict[str, Any]] = {
    "kafka": {
        "canonical_name": "Apache Kafka",
        "category": "Distributed Messaging & Streaming",
        "difficulty": "Intermediate",
        "estimated_hours": 14,
        "priority": "CRITICAL",
        "why_it_matters": "Core infrastructure for decoupled real-time event streaming, event sourcing, and high-throughput pipelines.",
        "resources": [
            {
                "title": "Apache Kafka Official Quickstart & Architecture Documentation",
                "type": "DOCUMENTATION",
                "url": "https://kafka.apache.org/documentation/#gettingStarted",
                "is_free": True,
                "badge": "Official Docs",
                "summary": "Covers topics, partitions, consumer groups, offset commits, and broker leader-follower replication."
            },
            {
                "title": "Confluent Developer: Kafka Fundamentals & Event Streaming Course",
                "type": "COURSE",
                "url": "https://developer.confluent.io/courses/apache-kafka/overview/",
                "is_free": True,
                "badge": "Free Video Course",
                "summary": "Deep visual guide on stream processing, serialization with Avro/Protobuf, and partition keys."
            },
            {
                "title": "Kafka Multi-Broker Docker Compose Sandbox",
                "type": "HANDS_ON",
                "url": "https://github.com/confluentinc/cp-all-in-one",
                "is_free": True,
                "badge": "Interactive Lab",
                "summary": "Spin up a full local Kafka cluster with Kafdrop / Control Center in 1 terminal command."
            }
        ],
        "hands_on_project": {
            "title": "Real-Time Event Ingestion Pipeline with Dead-Letter Retries",
            "description": "Construct an asynchronous pipeline publishing order state changes with partition keys and an automated dead-letter queue for unparseable payloads.",
            "deliverable": "A Dockerized publisher-consumer service processing 15,000 msg/sec with Prometheus consumer lag metrics."
        },
        "resume_bullet_sample": "Architected event-driven microservices using Apache Kafka, implementing idempotent consumer groups and partition-level parallelism to process 80K events/sec with zero message loss."
    },
    "kubernetes": {
        "canonical_name": "Kubernetes (K8s)",
        "category": "Container Orchestration & Cloud Native",
        "difficulty": "Advanced",
        "estimated_hours": 20,
        "priority": "CRITICAL",
        "why_it_matters": "The industry standard for deploying, scaling, and orchestrating containerized microservices in production.",
        "resources": [
            {
                "title": "Kubernetes Official Documentation & Interactive Katacoda Labs",
                "type": "DOCUMENTATION",
                "url": "https://kubernetes.io/docs/tutorials/kubernetes-basics/",
                "is_free": True,
                "badge": "Official Docs",
                "summary": "Interactive tutorials covering Pods, Deployments, Services, ConfigMaps, and Secrets."
            },
            {
                "title": "Kubernetes The Hard Way by Kelsey Hightower",
                "type": "HANDS_ON",
                "url": "https://github.com/kelseyhightower/kubernetes-the-hard-way",
                "is_free": True,
                "badge": "Deep Dive Guide",
                "summary": "Step-by-step architectural breakdown configuring etcd, kubelet, and control plane nodes without automation."
            },
            {
                "title": "Helm Official Packaging & Chart Guide",
                "type": "COURSE",
                "url": "https://helm.sh/docs/intro/quickstart/",
                "is_free": True,
                "badge": "Practical Tutorial",
                "summary": "Parameterized templating for reproducible zero-downtime Kubernetes rollouts."
            }
        ],
        "hands_on_project": {
            "title": "High-Availability Microservices Cluster with Ingress & HPA",
            "description": "Deploy a containerized application to a local Minikube/Kind cluster with Horizontal Pod Autoscaler (HPA) based on CPU/traffic and NGINX Ingress SSL termination.",
            "deliverable": "A complete Helm chart repository with liveness/readiness probes, resource limits, and auto-scaling rules."
        },
        "resume_bullet_sample": "Configured and maintained production Kubernetes clusters on AWS EKS, deploying Helm charts with Horizontal Pod Autoscalers (HPA) to maintain 99.99% service uptime under 3x traffic spikes."
    },
    "docker": {
        "canonical_name": "Docker & Containerization",
        "category": "DevOps & Packaging",
        "difficulty": "Beginner-Intermediate",
        "estimated_hours": 8,
        "priority": "HIGH",
        "why_it_matters": "Foundation of modern reproducible deployment, CI/CD pipelines, and microservice isolation.",
        "resources": [
            {
                "title": "Docker Official Orientation & Best Practices Guide",
                "type": "DOCUMENTATION",
                "url": "https://docs.docker.com/get-started/",
                "is_free": True,
                "badge": "Official Docs",
                "summary": "Dockerfile instructions, layer caching, volume mounts, and bridge networking."
            },
            {
                "title": "Docker Curriculum - Comprehensive Practical Training",
                "type": "COURSE",
                "url": "https://docker-curriculum.com/",
                "is_free": True,
                "badge": "Free Course",
                "summary": "Hands-on walk-through containerizing web servers, databases, and multi-container compositions."
            }
        ],
        "hands_on_project": {
            "title": "Ultra-Slim Multi-Stage Production Container",
            "description": "Convert a bulky application image into a hardened, non-root multi-stage build container under 45MB with security vulnerability scans (Trivy).",
            "deliverable": "Production Dockerfile with Alpine/Distroless base, caching optimization, and automated healthcheck scripts."
        },
        "resume_bullet_sample": "Engineered multi-stage Docker builds reducing image sizes from 850MB to 42MB, accelerating CI/CD container build and deployment times by 65%."
    },
    "redis": {
        "canonical_name": "Redis (In-Memory Data Store)",
        "category": "Caching & Fast Storage",
        "difficulty": "Intermediate",
        "estimated_hours": 10,
        "priority": "HIGH",
        "why_it_matters": "Sub-millisecond latency caching, distributed locks, session management, and rate limiting.",
        "resources": [
            {
                "title": "Redis University - Fast In-Memory Data Structures",
                "type": "COURSE",
                "url": "https://university.redis.com/",
                "is_free": True,
                "badge": "Official Free University",
                "summary": "Strings, Hashes, Sorted Sets, Streams, Bitmaps, and Redis Pub/Sub architecture."
            },
            {
                "title": "Redis Command Reference & Architecture Playbook",
                "type": "DOCUMENTATION",
                "url": "https://redis.io/commands/",
                "is_free": True,
                "badge": "Official Docs",
                "summary": "Detailed computational complexity O(1), memory policies, and cluster sharding."
            }
        ],
        "hands_on_project": {
            "title": "Distributed Rate Limiter & Token-Bucket using Redis Lua Scripts",
            "description": "Implement an atomic sliding-window rate limiter in Redis using Lua scripts to prevent race conditions across parallel app instances.",
            "deliverable": "A Python/Go middleware package handling 100,000 requests/sec with TTL auto-expiration."
        },
        "resume_bullet_sample": "Implemented distributed caching and atomic rate limiting using Redis and Lua scripting, reducing primary PostgreSQL database read load by 74% and cutting p99 latency to 12ms."
    },
    "postgresql": {
        "canonical_name": "PostgreSQL & Database Optimization",
        "category": "Relational Storage & Indexing",
        "difficulty": "Intermediate-Advanced",
        "estimated_hours": 12,
        "priority": "HIGH",
        "why_it_matters": "Rock-solid ACID transactions, advanced relational modeling, indexing strategies, and JSONB document storage.",
        "resources": [
            {
                "title": "Use The Index, Luke! - Guide to Database Performance",
                "type": "COURSE",
                "url": "https://use-the-index-luke.com/",
                "is_free": True,
                "badge": "Top Industry Guide",
                "summary": "Master B-Tree, GIN, GiST indexes, multicolumn indexing, and avoiding costly sequential table scans."
            },
            {
                "title": "PostgreSQL Official Documentation & EXPLAIN Tutorial",
                "type": "DOCUMENTATION",
                "url": "https://www.postgresql.org/docs/current/using-explain.html",
                "is_free": True,
                "badge": "Official Docs",
                "summary": "Analyzing query execution plans, buffer hits, index scans, and join algorithms."
            }
        ],
        "hands_on_project": {
            "title": "High-Volume Schema Optimization & EXPLAIN ANALYZE Audit",
            "description": "Take a 2,000,000-row unindexed database table with slow joins, analyze EXPLAIN execution plans, and optimize using composite indexes and table partitioning.",
            "deliverable": "A before/after benchmark report demonstrating an 85% reduction in query cost and execution time."
        },
        "resume_bullet_sample": "Optimized complex analytical queries and database schema in PostgreSQL using composite B-Tree/GIN indexing and partitioning, slashing execution time on 2M+ records from 4.2s to 85ms."
    },
    "python": {
        "canonical_name": "Python (FastAPI, Asyncio, Modern Python 3.11+)",
        "category": "Backend Engineering & Async",
        "difficulty": "Intermediate",
        "estimated_hours": 12,
        "priority": "CRITICAL",
        "why_it_matters": "High-productivity language powering modern async APIs, microservices, AI/ML pipelines, and data processing.",
        "resources": [
            {
                "title": "FastAPI Official Documentation & Tutorial",
                "type": "DOCUMENTATION",
                "url": "https://fastapi.tiangolo.com/tutorial/",
                "is_free": True,
                "badge": "Official Docs",
                "summary": "Async def routes, Pydantic v2 data validation, dependency injection, and automatic Swagger docs."
            },
            {
                "title": "Real Python: Async IO in Python Complete Walkthrough",
                "type": "COURSE",
                "url": "https://realpython.com/async-io-python/",
                "is_free": True,
                "badge": "In-Depth Tutorial",
                "summary": "Coroutines, event loops, tasks, gather, and thread/process executors."
            }
        ],
        "hands_on_project": {
            "title": "High-Concurrency Async REST API with Background Task Workers",
            "description": "Build an async FastAPI service that ingests bulk payloads, processes them concurrently with asyncio tasks, and delivers real-time status updates.",
            "deliverable": "A fully tested service with Pytest, 90%+ test coverage, and automated OpenAPI documentation."
        },
        "resume_bullet_sample": "Engineered high-throughput asynchronous REST microservices using Python 3.11 and FastAPI, handling 15,000 concurrent client connections with sub-30ms response times."
    },
    "golang": {
        "canonical_name": "Go (Golang)",
        "category": "High-Performance Backend & Concurrency",
        "difficulty": "Intermediate",
        "estimated_hours": 16,
        "priority": "HIGH",
        "why_it_matters": "Lightweight goroutines, fast compilation, low memory footprint, and powerhouse of cloud infrastructure.",
        "resources": [
            {
                "title": "A Tour of Go (Official Interactive Playground)",
                "type": "DOCUMENTATION",
                "url": "https://go.dev/tour/welcome/1",
                "is_free": True,
                "badge": "Official Interactive",
                "summary": "Pointers, structs, interfaces, goroutines, channels, and select statements."
            },
            {
                "title": "Go by Example - Hands-On Code Patterns",
                "type": "HANDS_ON",
                "url": "https://gobyexample.com/",
                "is_free": True,
                "badge": "Free Cheatsheet",
                "summary": "Concise runnable examples for worker pools, rate limiters, mutexes, and context cancellation."
            }
        ],
        "hands_on_project": {
            "title": "Concurrent Worker Pool & Streaming Data Aggregator",
            "description": "Construct a multi-threaded worker pool utilizing Go channels and sync.WaitGroup to concurrently scrape, normalize, and store 50,000 records.",
            "deliverable": "A compiled binary with unit benchmarks, zero race conditions (verified with -race), and graceful SIGTERM shutdown."
        },
        "resume_bullet_sample": "Developed high-concurrency microservices in Go using goroutines and buffered channels, processing 25,000 data items/sec with minimal 18MB resident memory footprint."
    },
    "aws": {
        "canonical_name": "Amazon Web Services (AWS)",
        "category": "Cloud Computing & Infrastructure",
        "difficulty": "Intermediate",
        "estimated_hours": 18,
        "priority": "HIGH",
        "why_it_matters": "Leading cloud provider; mastery of ECS/EKS, Lambda, S3, RDS, IAM, and VPC is mandatory for cloud software engineers.",
        "resources": [
            {
                "title": "AWS Skill Builder: Cloud Practitioner & Architect Path",
                "type": "COURSE",
                "url": "https://explore.skillbuilder.aws/",
                "is_free": True,
                "badge": "Official Free Training",
                "summary": "Core architectural concepts: VPC subnets, IAM role security, S3 storage tiers, and serverless Lambda."
            },
            {
                "title": "AWS Architecture Center - Reference Designs & Well-Architected Framework",
                "type": "DOCUMENTATION",
                "url": "https://aws.amazon.com/architecture/",
                "is_free": True,
                "badge": "Architecture Docs",
                "summary": "Reliability, security, performance efficiency, and cost optimization blueprints."
            }
        ],
        "hands_on_project": {
            "title": "Serverless Event Processing with S3, Lambda & DynamoDB",
            "description": "Create an automated event-driven pipeline where file uploads to S3 trigger an AWS Lambda function that parses data and stores normalized documents in DynamoDB.",
            "deliverable": "Infrastructure definition using AWS CDK or Terraform with least-privilege IAM policies."
        },
        "resume_bullet_sample": "Designed and deployed resilient multi-region cloud infrastructure on AWS (EKS, RDS, S3, SQS), reducing monthly operational hosting costs by 28% while improving fault tolerance."
    },
    "terraform": {
        "canonical_name": "Terraform & Infrastructure-as-Code (IaC)",
        "category": "Cloud Automation & DevOps",
        "difficulty": "Intermediate",
        "estimated_hours": 12,
        "priority": "HIGH",
        "why_it_matters": "Immutable, reproducible cloud infrastructure versioned in Git without manual console drift.",
        "resources": [
            {
                "title": "HashiCorp Learn: Terraform Tutorials",
                "type": "DOCUMENTATION",
                "url": "https://developer.hashicorp.com/terraform/tutorials",
                "is_free": True,
                "badge": "Official Tutorials",
                "summary": "HCL syntax, providers, state management, remote backends with S3 locking, and reusable modules."
            }
        ],
        "hands_on_project": {
            "title": "Modular Multi-Environment VPC & Cluster Architecture",
            "description": "Write reusable Terraform modules supporting dev, staging, and prod environments with isolated state files and automated plan verification in GitHub Actions.",
            "deliverable": "Git repository with clean HCL code, variable validation, and tflint security checks."
        },
        "resume_bullet_sample": "Standardized all cloud infrastructure into reusable Terraform modules with S3 remote state locking, cutting environment provisioning time from 2 days to 8 minutes."
    },
    "system design": {
        "canonical_name": "Distributed System Design & Scalability",
        "category": "Software Architecture",
        "difficulty": "Advanced",
        "estimated_hours": 24,
        "priority": "CRITICAL",
        "why_it_matters": "Crucial for senior engineering interviews and building fault-tolerant, horizontally scalable systems.",
        "resources": [
            {
                "title": "The System Design Primer by Donne Martin",
                "type": "HANDS_ON",
                "url": "https://github.com/donnemartin/system-design-primer",
                "is_free": True,
                "badge": "GitHub #1 Resource",
                "summary": "CAP theorem, load balancing, reverse proxies, database sharding, consistent hashing, and CDN caching."
            },
            {
                "title": "Designing Data-Intensive Applications (DDIA Notes & Summary)",
                "type": "COURSE",
                "url": "https://github.com/ept/ddia-references",
                "is_free": True,
                "badge": "Industry Standard",
                "summary": "Deep dive into replication lag, Raft/Paxos consensus, transactions, and event streams."
            }
        ],
        "hands_on_project": {
            "title": "Architectural Design Document (RFC) for Global URL Shortener or Messaging Service",
            "description": "Author a comprehensive production RFC covering capacity estimation (QPS, storage, bandwidth), API contracts, data schema, caching layer, and disaster recovery.",
            "deliverable": "A detailed 6-page Markdown architecture document with Mermaid diagrams and failure mode mitigation tables."
        },
        "resume_bullet_sample": "Spearheaded distributed system design for enterprise messaging engine, incorporating consistent hashing and multi-layer caching to achieve 99.999% availability and handle 500M daily API calls."
    },
    "qdrant": {
        "canonical_name": "Qdrant & Vector Search Databases",
        "category": "AI/ML Infrastructure & Vector Search",
        "difficulty": "Intermediate",
        "estimated_hours": 10,
        "priority": "HIGH",
        "why_it_matters": "Enables semantic search, Retrieval-Augmented Generation (RAG), and vector similarity matching across millions of embeddings.",
        "resources": [
            {
                "title": "Qdrant Official Documentation & Vector Search Quickstart",
                "type": "DOCUMENTATION",
                "url": "https://qdrant.tech/documentation/",
                "is_free": True,
                "badge": "Official Docs",
                "summary": "Payload filtering, HNSW graph indexing, distance metrics (Cosine, Dot, Euclidean), and snapshots."
            },
            {
                "title": "Semantic Vector Search & Hybrid Search Patterns",
                "type": "COURSE",
                "url": "https://qdrant.tech/documentation/tutorials/",
                "is_free": True,
                "badge": "Hands-On Tutorials",
                "summary": "Combining dense vector embeddings with exact keyword filters for precision."
            }
        ],
        "hands_on_project": {
            "title": "Hybrid Semantic Search Engine with Structured Metadata Filtering",
            "description": "Embed text documents using sentence-transformers, store vectors in Qdrant with payload metadata, and execute hybrid searches in sub-15ms.",
            "deliverable": "A Dockerized FastAPI microservice with vector upsert and query endpoints."
        },
        "resume_bullet_sample": "Engineered hybrid vector search subsystem using Qdrant and Sentence-Transformers, enabling semantic candidate retrieval across 100,000+ resumes with sub-25ms response latency."
    },
    "cicd": {
        "canonical_name": "CI/CD & Automated Testing (GitHub Actions)",
        "category": "DevOps & Quality Assurance",
        "difficulty": "Intermediate",
        "estimated_hours": 8,
        "priority": "HIGH",
        "why_it_matters": "Guarantees code reliability, automated test passes, linting, and automated zero-downtime deployment on Git push.",
        "resources": [
            {
                "title": "GitHub Actions Official Workflow Documentation",
                "type": "DOCUMENTATION",
                "url": "https://docs.github.com/en/actions",
                "is_free": True,
                "badge": "Official Docs",
                "summary": "Workflow triggers, job matrices, secrets management, artifact caching, and environment deployments."
            }
        ],
        "hands_on_project": {
            "title": "Automated Multi-Stage CI/CD Pipeline with Automated Testing & Container Push",
            "description": "Construct a GitHub Actions pipeline that runs Flake8/Black linters, executes Pytest suites with coverage reports, builds Docker images, and pushes to a container registry.",
            "deliverable": "A production .github/workflows YAML pipeline configuration with status badges."
        },
        "resume_bullet_sample": "Constructed end-to-end GitHub Actions CI/CD pipelines incorporating automated linting, test matrices, and container security scanning, cutting deployment cycle times by 50%."
    }
}


class RoadmapService:
    """Service to create personalized skill-gap roadmaps and suggest targeted resources."""

    def _normalize_key(self, skill: str) -> str:
        s = skill.strip().lower()
        # Common aliases
        if s in ["k8s", "k8", "kube"]:
            return "kubernetes"
        if s in ["apache kafka"]:
            return "kafka"
        if s in ["postgres", "pgsql", "psql"]:
            return "postgresql"
        if s in ["go", "golang"]:
            return "golang"
        if s in ["py", "python3"]:
            return "python"
        if s in ["ci/cd", "ci-cd", "github actions", "jenkins"]:
            return "cicd"
        if s in ["vector db", "vector search", "vector database"]:
            return "qdrant"
        if s in ["distributed systems", "system architecture"]:
            return "system design"
        if s in ["iac", "infrastructure as code"]:
            return "terraform"
        return s

    def _generate_dynamic_skill(self, skill_name: str) -> Dict[str, Any]:
        """Generate high-quality resources and projects for skills not in the curated dictionary."""
        clean_name = skill_name.strip()
        slug = re.sub(r'[^a-zA-Z0-9]+', '-', clean_name.lower()).strip('-')
        encoded = urllib.parse.quote_plus(clean_name)

        return {
            "canonical_name": clean_name.title(),
            "category": "Core Competency & Technical Domain",
            "difficulty": "Intermediate",
            "estimated_hours": 10,
            "priority": "HIGH",
            "why_it_matters": f"Frequently required technical standard for target engineering positions requiring {clean_name}.",
            "resources": [
                {
                    "title": f"{clean_name} Official Documentation & Reference Guides",
                    "type": "DOCUMENTATION",
                    "url": f"https://devdocs.io/#q={encoded}",
                    "is_free": True,
                    "badge": "Official Docs / DevDocs",
                    "summary": f"Comprehensive syntax references, API standards, and design patterns for {clean_name}."
                },
                {
                    "title": f"GitHub Community Repositories & Real-World Projects for {clean_name}",
                    "type": "HANDS_ON",
                    "url": f"https://github.com/topics/{slug}",
                    "is_free": True,
                    "badge": "Open-Source Repos",
                    "summary": f"Explore battle-tested open-source implementations, templates, and best practices in {clean_name}."
                },
                {
                    "title": f"{clean_name} Video Crash Course & Practical Masterclass",
                    "type": "COURSE",
                    "url": f"https://www.youtube.com/results?search_query={encoded}+full+course+tutorial",
                    "is_free": True,
                    "badge": "Video Tutorial",
                    "summary": f"Practical visual step-by-step masterclass covering setup, real-world examples, and pitfalls."
                }
            ],
            "hands_on_project": {
                "title": f"Production Implementation & Benchmarking of {clean_name}",
                "description": f"Build a modular, standalone component demonstrating mastery of {clean_name} integrated with unit tests and containerized execution.",
                "deliverable": f"A clean, documented GitHub repository featuring working examples and performance metrics for {clean_name}."
            },
            "resume_bullet_sample": f"Engineered and deployed production components utilizing {clean_name}, implementing industry best practices to improve reliability and throughput."
        }

    def generate_skill_roadmap(
        self,
        missing_skills: List[str],
        target_role: str = "Senior Software Engineer",
        experience_years: float = 3.0,
        candidate_skills: Optional[List[str]] = None,
        job_description: str = ""
    ) -> Dict[str, Any]:
        """
        Builds a prioritized, multi-phase learning roadmap with concrete resources,
        milestone projects, and ready-to-copy resume bullet points.
        """
        # Deduplicate and clean missing skills
        cleaned_skills = []
        seen = set()
        for s in (missing_skills or []):
            cs = s.strip()
            if cs and cs.lower() not in seen:
                seen.add(cs.lower())
                cleaned_skills.append(cs)

        is_leveling_roadmap = False
        if not cleaned_skills:
            is_leveling_roadmap = True
            role_lower = (target_role or "").lower()
            if any(w in role_lower for w in ["finance", "accountant", "accounting", "tax", "audit"]):
                cleaned_skills = ["Financial Modeling", "GAAP Accounting", "Advanced Excel & Macros", "Internal Controls & Audit", "Tax Compliance"]
            elif any(w in role_lower for w in ["data", "ml", "machine learning", "ai"]):
                cleaned_skills = ["Python", "Docker", "PostgreSQL", "Kafka", "AWS", "Qdrant"]
            elif any(w in role_lower for w in ["devops", "cloud", "sre", "infrastructure"]):
                cleaned_skills = ["Kubernetes", "Terraform", "CICD", "Docker", "AWS"]
            else:
                cleaned_skills = ["Kubernetes", "Kafka", "Redis", "System Design", "Docker", "AWS"]

        # Resolve skill resource objects
        skill_cards = []
        total_hours = 0
        for skill_name in cleaned_skills:
            norm_key = self._normalize_key(skill_name)
            if norm_key in SKILL_RESOURCE_CATALOG:
                data = dict(SKILL_RESOURCE_CATALOG[norm_key])
                # Preserve original name if user specific
                data["original_name"] = skill_name
            else:
                data = self._generate_dynamic_skill(skill_name)
                data["original_name"] = skill_name
            
            skill_cards.append(data)
            total_hours += data.get("estimated_hours", 10)

        # Sort: CRITICAL first, then HIGH
        priority_weights = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
        skill_cards.sort(key=lambda s: priority_weights.get(s.get("priority", "HIGH"), 1))

        # Partition into phases (e.g., Phase 1: Core Foundation, Phase 2: Architecture & Labs, Phase 3: Capstone & Portfolio)
        phases = []
        chunk_size = max(1, (len(skill_cards) + 2) // 3)

        phase_1_skills = skill_cards[:chunk_size]
        phase_2_skills = skill_cards[chunk_size:chunk_size * 2]
        phase_3_skills = skill_cards[chunk_size * 2:]

        if phase_1_skills:
            phases.append({
                "phase_number": 1,
                "title": "Phase 1: Core Foundations & Fast Acquisition",
                "duration": "Week 1",
                "badge": "Priority Focus",
                "focus_summary": "Master core syntax, architectural principles, and foundational concepts through official documentation and sandbox setups.",
                "skills": phase_1_skills
            })

        if phase_2_skills:
            phases.append({
                "phase_number": 2,
                "title": "Phase 2: Architectural Patterns & Hands-on Labs",
                "duration": "Week 2",
                "badge": "Applied Mastery",
                "focus_summary": "Tackle real-world scenarios, distributed edge cases, rate limiting, and failure handling through interactive sandboxes.",
                "skills": phase_2_skills
            })

        if phase_3_skills:
            phases.append({
                "phase_number": 3,
                "title": "Phase 3: Production Portfolio Integration & Resume Proof",
                "duration": "Week 3",
                "badge": "Proof of Work",
                "focus_summary": "Synthesize knowledge into production-grade capstone projects and update resume bullet points with quantifiable impact metrics.",
                "skills": phase_3_skills
            })

        # Calculate estimated total weeks
        est_weeks = max(1, len(phases))
        boost_potential = min(35, len(cleaned_skills) * 8)

        # Generate checklist tasks
        checklist = []
        task_id = 1
        for sk in skill_cards:
            name = sk.get("canonical_name", sk.get("original_name"))
            checklist.append({
                "id": f"task-roadmap-{task_id}",
                "skill": name,
                "task": f"Complete official docs & foundational tutorial for {name}",
                "completed": False
            })
            task_id += 1
            checklist.append({
                "id": f"task-roadmap-{task_id}",
                "skill": name,
                "task": f"Build hands-on milestone project: {sk.get('hands_on_project', {}).get('title', name)}",
                "completed": False
            })
            task_id += 1

        return {
            "has_gaps": True,
            "is_leveling_roadmap": is_leveling_roadmap,
            "target_role": target_role or "Target Role",
            "total_gaps": len(cleaned_skills),
            "estimated_weeks": est_weeks,
            "estimated_total_hours": total_hours,
            "readiness_score_boost": f"+{boost_potential}% Fit Potential",
            "phases": phases,
            "all_skills": skill_cards,
            "actionable_checklist": checklist,
            "resume_enhancement_tips": [
                "Incorporate quantifiable business impact metrics (e.g. 'processed 45K req/sec', 'reduced p99 latency by 35%').",
                "Lead each bullet with strong active power verbs like 'Architected', 'Engineered', 'Optimized', or 'Orchestrated'.",
                "Include direct links to public GitHub repositories demonstrating production-ready Dockerized microservices with CI/CD."
            ]
        }


# Singleton instance
roadmap_service = RoadmapService()
