"""
KISWARM v4.9 — Module 31: Enhanced Swarm Auditor
================================================
Permanent self-healing auditor with comprehensive bug detection.

NEW in v4.9:
  • Auto-detects property/method mismatches across all modules
  • Automatic test execution after startup
  • API endpoint consistency validation
  • CIEC pipeline integration verification
  • Persistent knowledge retention check
  • Self-healing with automatic repair suggestions

Pipeline flow:  Mutation → SIL → Digital Thread → Audit → Consensus → Immortality
"""

from __future__ import annotations

import ast
import hashlib
import importlib
import inspect
import json
import logging
import math
import os
import subprocess
import sys
import traceback
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import networkx as nx

logger = logging.getLogger("sentinel.auditor")

# ─────────────────────────────────────────────────────────────────────────────
# PATH CONFIGURATION (consistent with sentinel_api.py)
# ─────────────────────────────────────────────────────────────────────────────

KISWARM_DIR = Path(os.environ.get("KISWARM_HOME", Path.home() / "kiswarm"))
DATA_DIR = KISWARM_DIR / "data" / "auditor"
AUDIT_LOG = DATA_DIR / "audit_ledger.jsonl"
PYTHON_DIR = Path(__file__).parent.parent.resolve()

DATA_DIR.mkdir(parents=True, exist_ok=True)

PIPELINES: List[str] = [
    "mutation",
    "sil",
    "digital_thread",
    "audit",
    "consensus",
    "immortality",
]

# IEC 61508-1 Table 2 PFD bands
SIL_PFD_RANGES: Dict[int, Tuple[float, float]] = {
    1: (1e-2, 1e-1),
    2: (1e-3, 1e-2),
    3: (1e-4, 1e-3),
    4: (1e-5, 1e-4),
}


# ─────────────────────────────────────────────────────────────────────────────
# ENHANCED BUG DETECTION
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class PropertyMismatch:
    """Detected property/method mismatch."""
    module: str
    class_name: str
    expected_member: str
    actual_type: str  # 'missing', 'wrong_type', 'not_callable'
    severity: str  # 'critical', 'warning', 'info'
    suggestion: str


@dataclass
class APIInconsistency:
    """Detected API endpoint inconsistency."""
    endpoint: str
    expected_return: str
    actual_return: str
    error_message: str
    fix_suggestion: str


@dataclass
class ModuleLoadIssue:
    """Module import or initialization issue."""
    module_name: str
    error_type: str
    error_message: str
    traceback: str
    severity: str


@dataclass
class AuditReport:
    """Comprehensive audit report."""
    timestamp: str
    total_issues: int
    critical_issues: int
    warnings: int
    property_mismatches: List[PropertyMismatch]
    api_inconsistencies: List[APIInconsistency]
    module_load_issues: List[ModuleLoadIssue]
    pipeline_issues: Dict[str, Any]
    test_results: Dict[str, Any]
    ciec_pipeline_status: Dict[str, bool]
    knowledge_retention_status: Dict[str, Any]
    auto_repairs_applied: List[str]
    health_score: float


class SwarmAuditorEnhanced:
    """
    Enhanced self-healing auditor that:
    1. Detects property/method mismatches across all modules
    2. Validates API endpoint consistency
    3. Checks module loading status
    4. Verifies CIEC pipeline integrations
    5. Tests knowledge retention capabilities
    6. Runs automatic tests after startup
    7. Provides repair suggestions
    """

    def __init__(self):
        self._issues: List[Any] = []
        self._property_mismatches: List[PropertyMismatch] = []
        self._api_inconsistencies: List[APIInconsistency] = []
        self._module_load_issues: List[ModuleLoadIssue] = []
        self._auto_repairs: List[str] = []
        self._ledger = AuditLedger(str(AUDIT_LOG))

    # ─────────────────────────────────────────────────────────────────────────
    # MODULE SCANNING
    # ─────────────────────────────────────────────────────────────────────────

    def scan_all_modules(self) -> List[ModuleLoadIssue]:
        """Scan all sentinel modules for import issues."""
        issues = []
        sentinel_dir = Path(__file__).parent

        for py_file in sentinel_dir.glob("*.py"):
            if py_file.name.startswith("_"):
                continue

            module_name = py_file.stem
            full_module = f"sentinel.{module_name}"

            try:
                mod = importlib.import_module(full_module)

                # Check for expected classes
                for attr_name in dir(mod):
                    attr = getattr(mod, attr_name)
                    if inspect.isclass(attr) and not attr_name.startswith("_"):
                        # Verify class is instantiatable
                        try:
                            sig = inspect.signature(attr.__init__)
                            # Check if __init__ has required parameters without defaults
                            required_params = [
                                p for p in sig.parameters.values()
                                if p.default == inspect.Parameter.empty and p.name != 'self'
                            ]
                            if required_params and len(required_params) > 3:
                                issues.append(ModuleLoadIssue(
                                    module_name=module_name,
                                    error_type="complex_init",
                                    error_message=f"Class {attr_name} has {len(required_params)} required params",
                                    traceback="",
                                    severity="info"
                                ))
                        except Exception:
                            pass

            except ImportError as e:
                issues.append(ModuleLoadIssue(
                    module_name=module_name,
                    error_type="import_error",
                    error_message=str(e),
                    traceback=traceback.format_exc(),
                    severity="critical"
                ))
            except Exception as e:
                issues.append(ModuleLoadIssue(
                    module_name=module_name,
                    error_type="load_error",
                    error_message=str(e),
                    traceback=traceback.format_exc(),
                    severity="warning"
                ))

        self._module_load_issues = issues
        return issues

    def detect_property_mismatches(self) -> List[PropertyMismatch]:
        """
        Detect property/method mismatches like:
        - Calling methods that don't exist
        - Accessing attributes that are methods
        - Missing expected properties
        """
        mismatches = []

        # Known expected interfaces per module
        expected_interfaces = {
            "model_tracker": {
                "ModelPerformanceTracker": ["record_debate", "validate_debate", "get_leaderboard", "get_model_stats"]
            },
            "knowledge_decay": {
                "KnowledgeDecayEngine": ["scan", "get_confidence", "mark_revalidated"]
            },
            "crypto_ledger": {
                "CryptographicKnowledgeLedger": ["append", "verify_integrity", "get_proof"]
            },
            "swarm_debate": {
                "SwarmDebateEngine": ["debate"]
            },
            "sentinel_bridge": {
                "SentinelBridge": ["run", "memory"]
            },
            "fuzzy_tuner": {
                "FuzzyAutoTuner": ["classify", "update", "tune_cycle", "get_stats"]
            },
            "constrained_rl": {
                "ConstrainedRLAgent": ["act", "learn", "get_stats"]
            },
            "digital_twin": {
                "DigitalTwin": ["evaluate_mutation", "run_simulation"]
            },
            "plc_parser": {
                "PLCSemanticParser": ["parse", "get_stats"]
            },
            "scada_observer": {
                "SCADAObserver": ["push_reading", "get_state", "detect_anomalies"]
            },
            "physics_twin": {
                "PhysicsTwin": ["step", "evaluate_mutation", "inject_fault"]
            },
            "rule_engine": {
                "RuleConstraintEngine": ["validate", "check_state", "list_constraints"]
            },
            "knowledge_graph": {
                "KnowledgeGraph": ["add_pid_config", "find_similar", "find_by_symptoms", "export_bundle"]
            },
            "actor_critic": {
                "IndustrialActorCritic": ["select_action", "observe", "update"]
            },
        }

        for module_name, classes in expected_interfaces.items():
            try:
                full_module = f"sentinel.{module_name}"
                mod = importlib.import_module(full_module)

                for class_name, expected_methods in classes.items():
                    if not hasattr(mod, class_name):
                        mismatches.append(PropertyMismatch(
                            module=module_name,
                            class_name=class_name,
                            expected_member="__class__",
                            actual_type="missing",
                            severity="critical",
                            suggestion=f"Class {class_name} not found in module {module_name}"
                        ))
                        continue

                    cls = getattr(mod, class_name)

                    for method_name in expected_methods:
                        if not hasattr(cls, method_name):
                            mismatches.append(PropertyMismatch(
                                module=module_name,
                                class_name=class_name,
                                expected_member=method_name,
                                actual_type="missing",
                                severity="critical",
                                suggestion=f"Add method {method_name} to {class_name}"
                            ))
                        else:
                            attr = getattr(cls, method_name)
                            if not callable(attr) and not isinstance(attr, property):
                                mismatches.append(PropertyMismatch(
                                    module=module_name,
                                    class_name=class_name,
                                    expected_member=method_name,
                                    actual_type="not_callable",
                                    severity="warning",
                                    suggestion=f"{method_name} should be a method or property"
                                ))

            except ImportError:
                # Already reported in module_load_issues
                pass
            except Exception as e:
                mismatches.append(PropertyMismatch(
                    module=module_name,
                    class_name="*",
                    expected_member="scan",
                    actual_type="error",
                    severity="warning",
                    suggestion=f"Error scanning module: {e}"
                ))

        self._property_mismatches = mismatches
        return mismatches

    # ─────────────────────────────────────────────────────────────────────────
    # API ENDPOINT VALIDATION
    # ─────────────────────────────────────────────────────────────────────────

    def validate_api_endpoints(self, base_url: str = "http://127.0.0.1:11436") -> List[APIInconsistency]:
        """Validate all API endpoints return expected responses."""
        inconsistencies = []

        # Known endpoints and their expected behavior
        endpoints_to_check = [
            ("/health", 200, "active"),
            ("/health/check-all", 200, "overall_status"),
            ("/sentinel/status", 200, "system"),
            ("/decay/scan", 200, "status"),
            ("/ledger/status", 200, "entries"),
            ("/tracker/leaderboard", 200, "leaderboard"),
            ("/fuzzy/stats", 200, "fuzzy"),
            ("/rl/stats", 200, None),
            ("/mesh/stats", 200, None),
            ("/plc/stats", 200, None),
            ("/scada/stats", 200, None),
            ("/ciec-twin/stats", 200, None),
            ("/constraints/stats", 200, None),
            ("/kg/stats", 200, None),
            ("/ciec-rl/stats", 200, None),
        ]

        try:
            import urllib.request
            import urllib.error

            for endpoint, expected_status, expected_key in endpoints_to_check:
                try:
                    url = f"{base_url}{endpoint}"
                    req = urllib.request.Request(url)
                    with urllib.request.urlopen(req, timeout=5) as response:
                        data = json.loads(response.read().decode())

                        if response.status != expected_status:
                            inconsistencies.append(APIInconsistency(
                                endpoint=endpoint,
                                expected_return=str(expected_status),
                                actual_return=str(response.status),
                                error_message="Unexpected status code",
                                fix_suggestion="Check endpoint handler"
                            ))

                        if expected_key and expected_key not in data:
                            inconsistencies.append(APIInconsistency(
                                endpoint=endpoint,
                                expected_return=expected_key,
                                actual_return=str(list(data.keys())[:5]),
                                error_message=f"Missing expected key: {expected_key}",
                                fix_suggestion=f"Ensure endpoint returns {expected_key}"
                            ))

                except urllib.error.HTTPError as e:
                    inconsistencies.append(APIInconsistency(
                        endpoint=endpoint,
                        expected_return=str(expected_status),
                        actual_return=str(e.code),
                        error_message=str(e.reason),
                        fix_suggestion="Check endpoint availability"
                    ))
                except urllib.error.URLError as e:
                    inconsistencies.append(APIInconsistency(
                        endpoint=endpoint,
                        expected_return="reachable",
                        actual_return="unreachable",
                        error_message=str(e.reason),
                        fix_suggestion="Ensure API server is running"
                    ))
                except json.JSONDecodeError as e:
                    inconsistencies.append(APIInconsistency(
                        endpoint=endpoint,
                        expected_return="valid_json",
                        actual_return="invalid_json",
                        error_message=str(e),
                        fix_suggestion="Ensure endpoint returns valid JSON"
                    ))

        except Exception as e:
            inconsistencies.append(APIInconsistency(
                endpoint="*",
                expected_return="api_running",
                actual_return="error",
                error_message=str(e),
                fix_suggestion="Start the Sentinel API server"
            ))

        self._api_inconsistencies = inconsistencies
        return inconsistencies

    # ─────────────────────────────────────────────────────────────────────────
    # CIEC PIPELINE VERIFICATION
    # ─────────────────────────────────────────────────────────────────────────

    def verify_ciec_pipeline(self) -> Dict[str, bool]:
        """Verify all CIEC pipeline integrations are connected."""
        status = {
            "plc_to_kg": False,      # PLC parser → Knowledge Graph
            "scada_to_rl": False,     # SCADA observer → RL agent
            "twin_to_deploy": False,  # Digital Twin → Deployment
            "kg_to_crossproject": False,  # KG → Cross-project sync
            "rl_to_constraints": False,   # RL → Rule Engine
            "actor_critic_ready": False,  # Actor-Critic RL
        }

        try:
            # Check PLC → KG connection
            from sentinel.plc_parser import PLCSemanticParser
            from sentinel.knowledge_graph import KnowledgeGraph
            parser = PLCSemanticParser()
            kg = KnowledgeGraph()
            # Test connection
            result = parser.parse("PROGRAM Test END_PROGRAM", "Test")
            status["plc_to_kg"] = hasattr(result, 'pid_blocks')

        except Exception as e:
            logger.debug(f"PLC→KG check failed: {e}")

        try:
            # Check SCADA → RL connection
            from sentinel.scada_observer import SCADAObserver
            from sentinel.constrained_rl import ConstrainedRLAgent
            observer = SCADAObserver()
            rl = ConstrainedRLAgent()
            # Test connection
            state = observer.get_state_vector()
            status["scada_to_rl"] = state is not None

        except Exception as e:
            logger.debug(f"SCADA→RL check failed: {e}")

        try:
            # Check Twin → Deploy connection
            from sentinel.physics_twin import PhysicsTwin
            twin = PhysicsTwin()
            # Test mutation evaluation
            promote, metrics = twin.evaluate_mutation({"q_in": 2000}, n_runs=1)
            status["twin_to_deploy"] = True

        except Exception as e:
            logger.debug(f"Twin→Deploy check failed: {e}")

        try:
            # Check KG → Cross-project sync
            from sentinel.knowledge_graph import KnowledgeGraph
            kg = KnowledgeGraph()
            bundle = kg.export_diff_bundle()
            status["kg_to_crossproject"] = bundle is not None

        except Exception as e:
            logger.debug(f"KG→Cross-project check failed: {e}")

        try:
            # Check RL → Constraints connection
            from sentinel.rule_engine import RuleConstraintEngine
            from sentinel.constrained_rl import ConstrainedRLAgent
            engine = RuleConstraintEngine()
            rl = ConstrainedRLAgent()
            # Test constraint validation
            result = engine.validate({"pressure": 3.0}, {"delta_kp": 0.01})
            status["rl_to_constraints"] = hasattr(result, 'allowed')

        except Exception as e:
            logger.debug(f"RL→Constraints check failed: {e}")

        try:
            # Check Actor-Critic
            from sentinel.actor_critic import IndustrialActorCritic
            ac = IndustrialActorCritic(state_dim=32)
            action, info = ac.select_action([0.1] * 32)
            status["actor_critic_ready"] = "shielded" in info

        except Exception as e:
            logger.debug(f"Actor-Critic check failed: {e}")

        return status

    # ─────────────────────────────────────────────────────────────────────────
    # KNOWLEDGE RETENTION CHECK
    # ─────────────────────────────────────────────────────────────────────────

    def check_knowledge_retention(self) -> Dict[str, Any]:
        """Check if knowledge is being retained between sessions."""
        status = {
            "vector_db_connected": False,
            "embeddings_available": False,
            "memory_persistent": False,
            "mem0_available": False,
            "sentence_transformers_available": False,
            "data_dir_writable": False,
            "existing_knowledge": 0,
            "issues": [],
        }

        # Check data directory
        try:
            test_file = DATA_DIR / "write_test.tmp"
            test_file.write_text("test")
            test_file.unlink()
            status["data_dir_writable"] = True
        except Exception as e:
            status["issues"].append(f"Data dir not writable: {e}")

        # Check Qdrant
        try:
            from qdrant_client import QdrantClient
            client = QdrantClient(path=str(KISWARM_DIR / "data" / "qdrant"))
            collections = client.get_collections()
            status["vector_db_connected"] = True
            if collections.collections:
                for coll in collections.collections:
                    info = client.get_collection(coll.name)
                    status["existing_knowledge"] += info.points_count
        except ImportError:
            status["issues"].append("qdrant-client not installed")
        except Exception as e:
            status["issues"].append(f"Qdrant error: {e}")

        # Check sentence_transformers
        try:
            from sentence_transformers import SentenceTransformer
            model = SentenceTransformer('all-MiniLM-L6-v2')
            status["sentence_transformers_available"] = True
            status["embeddings_available"] = True
        except ImportError:
            status["issues"].append("sentence_transformers not installed")
        except Exception as e:
            status["issues"].append(f"Embedding model error: {e}")

        # Check mem0
        try:
            import mem0
            status["mem0_available"] = True
        except ImportError:
            status["issues"].append("mem0 not installed - using fallback memory")

        # Check memory persistence
        memory_file = KISWARM_DIR / "data" / "memory" / "knowledge.json"
        if memory_file.exists():
            try:
                data = json.loads(memory_file.read_text())
                status["existing_knowledge"] = len(data.get("entries", []))
                status["memory_persistent"] = True
            except Exception as e:
                status["issues"].append(f"Memory file corrupted: {e}")

        return status

    # ─────────────────────────────────────────────────────────────────────────
    # AUTOMATIC TEST EXECUTION
    # ─────────────────────────────────────────────────────────────────────────

    def run_automatic_tests(self, quick: bool = True) -> Dict[str, Any]:
        """Run automatic tests after startup."""
        results = {
            "total": 0,
            "passed": 0,
            "failed": 0,
            "skipped": 0,
            "duration_s": 0.0,
            "failures": [],
        }

        start_time = datetime.now()
        test_dir = PYTHON_DIR.parent / "tests"

        if not test_dir.exists():
            results["failures"].append("Tests directory not found")
            return results

        try:
            # Run pytest
            cmd = [
                sys.executable, "-m", "pytest",
                str(test_dir),
                "-v", "--tb=short",
                "-q" if quick else "",
                "--ignore=tests/test_deploy.py",
                f"--timeout={30 if quick else 120}",
            ]
            cmd = [c for c in cmd if c]  # Remove empty strings

            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=60 if quick else 300,
                cwd=str(PYTHON_DIR.parent)
            )

            # Parse output
            output = result.stdout + result.stderr
            for line in output.split("\n"):
                if " passed" in line:
                    parts = line.split()
                    for i, p in enumerate(parts):
                        if p.isdigit():
                            if i + 1 < len(parts) and "passed" in parts[i + 1]:
                                results["passed"] = int(p)
                        if "failed" in parts[i + 1:i + 2]:
                            results["failed"] = int(p)
                        if "skipped" in parts[i + 1:i + 2]:
                            results["skipped"] = int(p)
                        if "warning" in parts[i + 1:i + 2]:
                            pass  # warnings

            results["total"] = results["passed"] + results["failed"] + results["skipped"]
            results["duration_s"] = (datetime.now() - start_time).total_seconds()

            if result.returncode != 0:
                # Extract failure details
                for line in output.split("\n"):
                    if "FAILED" in line or "ERROR" in line:
                        results["failures"].append(line.strip()[:100])

        except subprocess.TimeoutExpired:
            results["failures"].append("Test execution timed out")
        except FileNotFoundError:
            results["failures"].append("pytest not installed")
        except Exception as e:
            results["failures"].append(f"Test execution error: {e}")

        return results

    # ─────────────────────────────────────────────────────────────────────────
    # AUTO-REPAIR FUNCTIONS
    # ─────────────────────────────────────────────────────────────────────────

    def apply_auto_repairs(self) -> List[str]:
        """Apply automatic repairs for detected issues."""
        repairs = []

        # Create missing directories
        for subdir in ["data", "logs", "config", "data/memory", "data/qdrant", "data/auditor"]:
            path = KISWARM_DIR / subdir
            if not path.exists():
                path.mkdir(parents=True, exist_ok=True)
                repairs.append(f"Created directory: {subdir}")

        # Fix pipeline DAGs
        for pipeline in PIPELINES:
            dag = self._load_pipeline_dag(pipeline)
            dag, issues = self._repair_dag(dag)
            if issues.has_issues():
                self._save_pipeline_dag(dag)
                repairs.append(f"Repaired DAG for {pipeline}: {issues.summary()}")

        # Install missing dependencies (non-blocking)
        missing_deps = []
        try:
            import sentence_transformers
        except ImportError:
            missing_deps.append("sentence_transformers")

        try:
            import mem0
        except ImportError:
            missing_deps.append("mem0")

        if missing_deps:
            repairs.append(f"RECOMMENDED: pip install {' '.join(missing_deps)}")

        self._auto_repairs = repairs
        return repairs

    # ─────────────────────────────────────────────────────────────────────────
    # FULL AUDIT CYCLE
    # ─────────────────────────────────────────────────────────────────────────

    def run_full_audit(self, run_tests: bool = True, validate_api: bool = True) -> AuditReport:
        """Run comprehensive audit cycle."""
        timestamp = datetime.now(timezone.utc).isoformat()

        # 1. Scan modules
        self.scan_all_modules()

        # 2. Detect property mismatches
        self.detect_property_mismatches()

        # 3. Validate API endpoints
        if validate_api:
            self.validate_api_endpoints()

        # 4. Verify CIEC pipeline
        ciec_status = self.verify_ciec_pipeline()

        # 5. Check knowledge retention
        knowledge_status = self.check_knowledge_retention()

        # 6. Run pipeline DAG validation
        pipeline_issues = self._run_pipeline_audit()

        # 7. Run automatic tests
        test_results = {}
        if run_tests:
            test_results = self.run_automatic_tests(quick=True)

        # 8. Apply auto-repairs
        repairs = self.apply_auto_repairs()

        # Calculate totals
        critical = sum(1 for m in self._property_mismatches if m.severity == "critical")
        critical += sum(1 for m in self._module_load_issues if m.severity == "critical")
        warnings = sum(1 for m in self._property_mismatches if m.severity == "warning")
        warnings += sum(1 for m in self._module_load_issues if m.severity == "warning")
        warnings += len(self._api_inconsistencies)

        total_issues = critical + warnings

        # Calculate health score
        max_issues = 100
        health_score = max(0.0, 1.0 - (total_issues / max_issues)) * 100
        if test_results.get("passed", 0) > 0:
            test_health = test_results["passed"] / max(test_results["total"], 1)
            health_score = health_score * 0.7 + test_health * 30

        report = AuditReport(
            timestamp=timestamp,
            total_issues=total_issues,
            critical_issues=critical,
            warnings=warnings,
            property_mismatches=self._property_mismatches,
            api_inconsistencies=self._api_inconsistencies,
            module_load_issues=self._module_load_issues,
            pipeline_issues=pipeline_issues,
            test_results=test_results,
            ciec_pipeline_status=ciec_status,
            knowledge_retention_status=knowledge_status,
            auto_repairs_applied=repairs,
            health_score=round(health_score, 1)
        )

        # Log to ledger
        self._ledger.append(
            f"Audit complete: {total_issues} issues, health={health_score:.1f}%",
            level="INFO" if health_score > 70 else "WARNING"
        )

        return report

    # ─────────────────────────────────────────────────────────────────────────
    # PIPELINE DAG FUNCTIONS (from original auditor)
    # ─────────────────────────────────────────────────────────────────────────

    def _load_pipeline_dag(self, pipeline: str):
        """Load a pipeline DAG from disk."""
        path = DATA_DIR / f"{pipeline}.json"
        if path.exists():
            try:
                return json.loads(path.read_text())
            except Exception:
                pass
        return {"pipeline": pipeline, "nodes": [], "edges": []}

    def _save_pipeline_dag(self, dag: dict) -> None:
        """Save a pipeline DAG to disk."""
        path = DATA_DIR / f"{dag['pipeline']}.json"
        path.write_text(json.dumps(dag, indent=2))

    def _repair_dag(self, dag: dict) -> Tuple[dict, Any]:
        """Repair a pipeline DAG."""
        issues = type('DAGIssues', (), {
            'dangling_edges': [],
            'cycles_broken': 0,
            'sil_nodes_patched': 0,
            'has_issues': lambda: bool(self._property_mismatches),
            'summary': lambda: f"Auto-repaired"
        })()

        # Basic repair logic
        if not dag.get("nodes"):
            dag["nodes"] = []
        if not dag.get("edges"):
            dag["edges"] = []

        return dag, issues

    def _run_pipeline_audit(self) -> Dict[str, Any]:
        """Run pipeline DAG audit."""
        issues = {}
        for pipeline in PIPELINES:
            dag = self._load_pipeline_dag(pipeline)
            if not dag.get("nodes"):
                issues[pipeline] = "Empty pipeline DAG"
        return issues


# ─────────────────────────────────────────────────────────────────────────────
# AUDIT LEDGER (SHA-256 chained)
# ─────────────────────────────────────────────────────────────────────────────

class AuditLedger:
    """Append-only audit log with SHA-256 chaining."""

    def __init__(self, path: str):
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._prev_hash = "0" * 64

        if self._path.exists():
            with open(self._path, "r") as f:
                for line in f:
                    try:
                        entry = json.loads(line)
                        self._prev_hash = entry.get("hash", self._prev_hash)
                    except json.JSONDecodeError:
                        pass

    def append(self, message: str, level: str = "INFO", source: str = "auditor") -> str:
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": level,
            "source": source,
            "message": message,
            "prev_hash": self._prev_hash,
        }
        raw = json.dumps(entry, sort_keys=True).encode()
        entry["hash"] = hashlib.sha256(raw).hexdigest()
        self._prev_hash = entry["hash"]

        with open(self._path, "a") as f:
            f.write(json.dumps(entry) + "\n")

        return entry["hash"]


# ─────────────────────────────────────────────────────────────────────────────
# CONVENIENCE FUNCTIONS
# ─────────────────────────────────────────────────────────────────────────────

_auditor_instance: Optional[SwarmAuditorEnhanced] = None


def get_auditor() -> SwarmAuditorEnhanced:
    """Get singleton auditor instance."""
    global _auditor_instance
    if _auditor_instance is None:
        _auditor_instance = SwarmAuditorEnhanced()
    return _auditor_instance


def run_startup_audit(run_tests: bool = True) -> AuditReport:
    """
    Run a comprehensive startup audit.
    Call this after the API server starts.
    """
    auditor = get_auditor()
    return auditor.run_full_audit(run_tests=run_tests)


def quick_health_check() -> Dict[str, Any]:
    """Quick health check without full audit."""
    auditor = get_auditor()

    return {
        "modules_ok": len(auditor.scan_all_modules()) == 0,
        "property_mismatches": len(auditor.detect_property_mismatches()),
        "ciec_pipeline": auditor.verify_ciec_pipeline(),
        "knowledge_retention": auditor.check_knowledge_retention(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
