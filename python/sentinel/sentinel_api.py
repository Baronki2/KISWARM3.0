"""
KISWARM v4.9 — SENTINEL API SERVER
====================================
Enterprise AI Governance + Industrial Cognitive Platform
Port: 11436 | P2P: 11440 | Control: 11441

Comprehensive REST interface covering 49+ modules and 270+ endpoints.

Features:
  - Consistent path management with pathlib
  - Centralized KISWARM_DIR configuration  
  - Startup health verification
  - Global exception handling
  - Input validation for all POST endpoints
  - Graceful degradation messages

Author: KISWARM Project (Baron Marco Paolo Ialongo)
Version: 4.9
"""

# ═══════════════════════════════════════════════════════════════════════════════
# SECTION 1: IMPORTS AND PATH CONFIGURATION
# ═══════════════════════════════════════════════════════════════════════════════

import asyncio
import datetime
import json
import logging
import os
import sys
import subprocess
import traceback
import functools
from pathlib import Path
from typing import Any, Dict, List, Optional, Callable

# ── Path Management ────────────────────────────────────────────────────────────

# Centralized KISWARM directory configuration
KISWARM_DIR = Path(os.environ.get("KISWARM_HOME", Path.home() / "kiswarm"))
PYTHON_DIR = Path(__file__).parent.parent.resolve()
LOG_DIR = KISWARM_DIR / "logs"
DATA_DIR = KISWARM_DIR / "data"
CONFIG_DIR = KISWARM_DIR / "config"

# Ensure directories exist
for _dir in [LOG_DIR, DATA_DIR, CONFIG_DIR]:
    _dir.mkdir(parents=True, exist_ok=True)

# Add Python directory to path
sys.path.insert(0, str(PYTHON_DIR))


def validate_paths() -> Dict[str, Any]:
    """Validate all required paths exist and are writable."""
    results = {"valid": True, "paths": {}}
    
    for name, path in [
        ("kiswarm_home", KISWARM_DIR),
        ("python_dir", PYTHON_DIR),
        ("log_dir", LOG_DIR),
        ("data_dir", DATA_DIR),
        ("config_dir", CONFIG_DIR),
    ]:
        exists = path.exists()
        writable = os.access(path, os.W_OK) if exists else False
        
        results["paths"][name] = {
            "path": str(path),
            "exists": exists,
            "writable": writable,
        }
        
        if not exists:
            results["valid"] = False
    
    return results


# ── Flask Setup with Auto-Install ──────────────────────────────────────────────

try:
    from flask import Flask, jsonify, request, Response
    from flask_cors import CORS
except ImportError:
    subprocess.run([sys.executable, "-m", "pip", "install", "flask", "flask-cors"], check=True)
    from flask import Flask, jsonify, request, Response
    from flask_cors import CORS


# ═══════════════════════════════════════════════════════════════════════════════
# SECTION 2: LOGGING CONFIGURATION
# ═══════════════════════════════════════════════════════════════════════════════

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [SENTINEL-API] %(levelname)s: %(message)s",
    handlers=[
        logging.FileHandler(LOG_DIR / "sentinel_api.log"),
        logging.StreamHandler(),
    ],
)
logger = logging.getLogger("sentinel_api")


# ═══════════════════════════════════════════════════════════════════════════════
# SECTION 3: FLASK APP AND MIDDLEWARE
# ═══════════════════════════════════════════════════════════════════════════════

app = Flask(__name__)
CORS(app)

# Configuration
app.config["JSON_SORT_KEYS"] = False
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024  # 16MB max request size


# ── Global Exception Handler ───────────────────────────────────────────────────

@app.errorhandler(Exception)
def handle_exception(e: Exception) -> tuple:
    """Global exception handler for all unhandled errors."""
    error_id = datetime.datetime.now().strftime("%Y%m%d%H%M%S%f")
    
    logger.error(f"[ErrorID: {error_id}] Unhandled exception: {type(e).__name__}: {e}")
    logger.debug(traceback.format_exc())
    
    # Check if it's a known error type
    if isinstance(e, ValueError):
        return jsonify({
            "status": "error",
            "error": str(e),
            "error_id": error_id,
            "type": "validation_error"
        }), 400
    elif isinstance(e, KeyError):
        return jsonify({
            "status": "error",
            "error": f"Missing required field: {e}",
            "error_id": error_id,
            "type": "missing_field"
        }), 400
    elif isinstance(e, ImportError):
        return jsonify({
            "status": "error",
            "error": f"Module not available: {e}",
            "error_id": error_id,
            "type": "dependency_error",
            "message": "A required dependency is missing. Check installation."
        }), 503
    else:
        return jsonify({
            "status": "error",
            "error": "Internal server error",
            "error_id": error_id,
            "type": "internal_error",
            "message": "An unexpected error occurred. Check logs for details."
        }), 500


@app.errorhandler(404)
def handle_404(e):
    """Handle not found errors with helpful message."""
    return jsonify({
        "status": "error",
        "error": "Endpoint not found",
        "hint": "Check /health/endpoints for available endpoints"
    }), 404


@app.errorhandler(405)
def handle_405(e):
    """Handle method not allowed errors."""
    return jsonify({
        "status": "error",
        "error": "Method not allowed",
        "hint": "Check the endpoint's allowed methods"
    }), 405


# ── Request Validation Decorator ───────────────────────────────────────────────

def validate_json(*required_fields: str):
    """
    Decorator to validate JSON request body has required fields.
    Usage: @validate_json("field1", "field2")
    """
    def decorator(f: Callable) -> Callable:
        @functools.wraps(f)
        def wrapper(*args, **kwargs):
            if not request.is_json:
                return jsonify({
                    "status": "error",
                    "error": "Content-Type must be application/json"
                }), 400
            
            data = request.get_json(silent=True)
            if data is None:
                return jsonify({
                    "status": "error",
                    "error": "Invalid JSON body"
                }), 400
            
            missing = [field for field in required_fields if field not in data]
            if missing:
                return jsonify({
                    "status": "error",
                    "error": f"Missing required fields: {', '.join(missing)}"
                }), 400
            
            return f(*args, **kwargs)
        return wrapper
    return decorator


def safe_float(value: Any, default: float = 0.0, min_val: float = None, max_val: float = None) -> float:
    """Safely convert value to float with bounds checking."""
    try:
        result = float(value) if value is not None else default
        if min_val is not None:
            result = max(result, min_val)
        if max_val is not None:
            result = min(result, max_val)
        return result
    except (ValueError, TypeError):
        return default


def safe_int(value: Any, default: int = 0, min_val: int = None, max_val: int = None) -> int:
    """Safely convert value to int with bounds checking."""
    try:
        result = int(value) if value is not None else default
        if min_val is not None:
            result = max(result, min_val)
        if max_val is not None:
            result = min(result, max_val)
        return result
    except (ValueError, TypeError):
        return default


# ── Async Helper ───────────────────────────────────────────────────────────────

def run_async(coro):
    """
    Run an async coroutine in the sync Flask context.
    Uses a single event loop per thread for efficiency.
    """
    try:
        loop = asyncio.get_event_loop()
        if loop.is_closed():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(coro)


# ═══════════════════════════════════════════════════════════════════════════════
# SECTION 4: MODULE IMPORTS WITH GRACEFUL DEGRADATION
# ═══════════════════════════════════════════════════════════════════════════════

_module_status: Dict[str, Dict[str, Any]] = {}

def _import_module(name: str, import_path: str) -> Optional[Any]:
    """Import a module with error tracking for graceful degradation."""
    try:
        module = __import__(import_path, fromlist=[name])
        _module_status[name] = {"status": "ok", "error": None}
        return module
    except ImportError as e:
        _module_status[name] = {"status": "missing", "error": str(e)}
        logger.warning(f"Module '{name}' not available: {e}")
        return None
    except Exception as e:
        _module_status[name] = {"status": "error", "error": str(e)}
        logger.error(f"Error loading module '{name}': {e}")
        return None


# Core modules (required)
try:
    from sentinel.sentinel_bridge import SentinelBridge, IntelligencePacket
    from sentinel.swarm_debate import SwarmDebateEngine
    from sentinel.semantic_conflict import SemanticConflictDetector
    from sentinel.knowledge_decay import KnowledgeDecayEngine
    from sentinel.model_tracker import ModelPerformanceTracker
    from sentinel.crypto_ledger import CryptographicKnowledgeLedger
    from sentinel.retrieval_guard import DifferentialRetrievalGuard
    from sentinel.prompt_firewall import AdversarialPromptFirewall
    CORE_MODULES_LOADED = True
except ImportError as e:
    logger.error(f"Failed to load core modules: {e}")
    CORE_MODULES_LOADED = False

# v3.0 modules
try:
    from sentinel.fuzzy_tuner import FuzzyAutoTuner
    from sentinel.constrained_rl import ConstrainedRLAgent, SwarmState, SwarmAction
    from sentinel.digital_twin import DigitalTwin
    from sentinel.federated_mesh import (
        FederatedMeshCoordinator, FederatedMeshNode,
        NodeShare, compute_attestation,
    )
    V3_MODULES_LOADED = True
except ImportError as e:
    logger.warning(f"Some v3.0 modules not available: {e}")
    V3_MODULES_LOADED = False


# ═══════════════════════════════════════════════════════════════════════════════
# SECTION 5: SINGLETONS INITIALIZATION
# ═══════════════════════════════════════════════════════════════════════════════

_start = datetime.datetime.now()
_stats = {
    "extractions": 0, "debates": 0, "searches": 0,
    "firewall_scans": 0, "firewall_blocked": 0,
    "decay_scans": 0, "ledger_verifications": 0, "guard_assessments": 0,
    "fuzzy_classifies": 0, "fuzzy_tune_cycles": 0,
    "rl_actions": 0, "rl_learn_steps": 0,
    "twin_evaluations": 0, "twin_accepted": 0,
    "mesh_rounds": 0, "mesh_shares": 0,
    "errors_handled": 0,
}

# Initialize singletons with error handling
_bridge = _debate = _conflict = _decay = _tracker = _ledger = _guard = _firewall = None
_fuzzy = _rl = _twin = _mesh = None

if CORE_MODULES_LOADED:
    try:
        _bridge = SentinelBridge()
        _debate = SwarmDebateEngine()
        _conflict = SemanticConflictDetector()
        _decay = KnowledgeDecayEngine()
        _tracker = ModelPerformanceTracker()
        _ledger = CryptographicKnowledgeLedger()
        _guard = DifferentialRetrievalGuard(ledger=_ledger, decay_engine=_decay)
        _firewall = AdversarialPromptFirewall()
    except Exception as e:
        logger.error(f"Error initializing core singletons: {e}")

if V3_MODULES_LOADED:
    try:
        _fuzzy = FuzzyAutoTuner()
        _rl = ConstrainedRLAgent()
        _twin = DigitalTwin()
        _mesh = FederatedMeshCoordinator(param_dim=8)
    except Exception as e:
        logger.warning(f"Error initializing v3.0 singletons: {e}")


# ═══════════════════════════════════════════════════════════════════════════════
# SECTION 6: HEALTH CHECK ENDPOINTS
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/health")
def health():
    """Basic health check endpoint."""
    uptime = (datetime.datetime.now() - _start).total_seconds()
    return jsonify({
        "status": "active",
        "service": "KISWARM-SENTINEL-v4.9",
        "version": "4.9",
        "port": 11436,
        "uptime": round(uptime, 1),
        "timestamp": datetime.datetime.now().isoformat(),
    })


@app.route("/health/check-all")
def health_check_all():
    """
    Comprehensive startup health check that validates all components.
    Returns detailed status of each subsystem.
    """
    checks = {}
    all_healthy = True

    # 1. Core Components Health
    components = [
        ("bridge", lambda: _bridge is not None),
        ("debate_engine", lambda: _debate is not None),
        ("conflict_detector", lambda: _conflict is not None),
        ("decay_engine", lambda: _decay is not None),
        ("model_tracker", lambda: _tracker is not None),
        ("crypto_ledger", lambda: _ledger is not None),
        ("retrieval_guard", lambda: _guard is not None),
        ("prompt_firewall", lambda: _firewall is not None),
        ("fuzzy_tuner", lambda: _fuzzy is not None),
        ("rl_agent", lambda: _rl is not None),
        ("digital_twin", lambda: _twin is not None),
        ("federated_mesh", lambda: _mesh is not None),
    ]

    for name, check_fn in components:
        try:
            healthy = check_fn()
            checks[name] = {"status": "ok" if healthy else "degraded", "error": None}
            if not healthy:
                all_healthy = False
        except Exception as e:
            checks[name] = {"status": "error", "error": str(e)}
            all_healthy = False

    # 2. Memory System Check (Qdrant)
    if _bridge is not None:
        try:
            memory_ok = _bridge.memory.client is not None
            checks["qdrant_memory"] = {"status": "ok" if memory_ok else "degraded",
                                       "connected": memory_ok}
        except Exception as e:
            checks["qdrant_memory"] = {"status": "error", "error": str(e)}
            all_healthy = False

    # 3. Ollama LLM Check
    try:
        import ollama
        models = ollama.list()
        if hasattr(models, 'models'):
            model_count = len(models.models) if models.models else 0
        elif isinstance(models, dict):
            model_count = len(models.get('models', []))
        else:
            model_count = 0
        checks["ollama"] = {"status": "ok", "models_available": model_count}
    except Exception as e:
        checks["ollama"] = {"status": "degraded", "error": str(e)}

    # 4. Ledger Integrity Check
    if _ledger is not None:
        try:
            checks["ledger_integrity"] = {
                "status": "ok",
                "entries": _ledger.size,
                "root": _ledger.root[:16] + "..." if _ledger.root else "empty"
            }
        except Exception as e:
            checks["ledger_integrity"] = {"status": "error", "error": str(e)}

    # 5. Decay Engine Check
    if _decay is not None:
        try:
            report = _decay.scan()
            checks["decay_engine"] = {
                "status": "ok",
                "scanned": report.scanned,
                "needs_revalidation": report.needs_revalidation
            }
        except Exception as e:
            checks["decay_engine"] = {"status": "error", "error": str(e)}

    # 6. Model Tracker Check
    if _tracker is not None:
        try:
            board = _tracker.get_leaderboard()
            checks["model_tracker"] = {"status": "ok", "models_tracked": len(board)}
        except Exception as e:
            checks["model_tracker"] = {"status": "error", "error": str(e)}

    # 7. Firewall Check
    if _firewall is not None:
        try:
            test_scan = _firewall.scan("test query")
            checks["firewall"] = {"status": "ok", "test_passed": not test_scan.blocked}
        except Exception as e:
            checks["firewall"] = {"status": "error", "error": str(e)}

    # 8. Sentence Transformers Check
    try:
        from sentence_transformers import SentenceTransformer
        checks["sentence_transformers"] = {"status": "ok", "available": True}
    except ImportError:
        checks["sentence_transformers"] = {"status": "degraded",
                                           "error": "Not installed - semantic embeddings unavailable"}

    # 9. Path Validation
    checks["paths"] = validate_paths()

    # Summary
    uptime = (datetime.datetime.now() - _start).total_seconds()
    return jsonify({
        "overall_status": "healthy" if all_healthy else "degraded",
        "uptime_seconds": round(uptime, 1),
        "timestamp": datetime.datetime.now().isoformat(),
        "checks": checks,
        "stats": _stats,
        "module_status": _module_status,
    })


@app.route("/health/endpoints")
def health_endpoints():
    """List all registered endpoints with their methods."""
    endpoints = {}
    for rule in app.url_map.iter_rules():
        if rule.endpoint != 'static':
            endpoints[rule.rule] = list(rule.methods - {'HEAD', 'OPTIONS'})
    
    return jsonify({
        "status": "success",
        "total_endpoints": len(endpoints),
        "endpoints": endpoints,
    })


@app.route("/health/validate-endpoints", methods=["POST"])
def health_validate_endpoints():
    """
    Validate that all GET endpoints return 200.
    POST endpoints are validated for input handling.
    """
    import urllib.request
    import urllib.error
    
    results = {"passed": [], "failed": [], "skipped": []}
    base_url = "http://127.0.0.1:11436"
    
    for rule in app.url_map.iter_rules():
        if rule.endpoint == 'static':
            continue
            
        endpoint = rule.rule
        methods = list(rule.methods - {'HEAD', 'OPTIONS'})
        
        # Skip endpoints with path parameters
        if '<' in endpoint and '>' in endpoint:
            results["skipped"].append({
                "endpoint": endpoint,
                "reason": "Path parameters required"
            })
            continue
        
        # Only test GET endpoints
        if 'GET' in methods:
            try:
                # Internal test without HTTP
                with app.test_client() as client:
                    response = client.get(endpoint)
                    if response.status_code == 200:
                        results["passed"].append(endpoint)
                    else:
                        results["failed"].append({
                            "endpoint": endpoint,
                            "status": response.status_code
                        })
            except Exception as e:
                results["failed"].append({
                    "endpoint": endpoint,
                    "error": str(e)
                })
        else:
            results["skipped"].append({
                "endpoint": endpoint,
                "reason": "Non-GET method required"
            })
    
    return jsonify({
        "status": "success",
        "summary": {
            "passed": len(results["passed"]),
            "failed": len(results["failed"]),
            "skipped": len(results["skipped"])
        },
        "results": results
    })


# ═══════════════════════════════════════════════════════════════════════════════
# SECTION 7: CORE AKE ENDPOINTS
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/sentinel/extract", methods=["POST"])
@validate_json("query")
def extract():
    """Trigger knowledge extraction from query."""
    data = request.get_json()
    query = data.get("query", "").strip()
    
    if _bridge is None:
        return jsonify({
            "status": "error",
            "error": "Bridge module not initialized",
            "message": "Check if core modules are properly loaded"
        }), 503

    # Firewall check
    if _firewall is not None:
        fw = _firewall.scan_query(query)
        if fw.blocked:
            return jsonify({
                "status": "blocked",
                "firewall": {
                    "threat_score": fw.threat_score,
                    "threats": list(fw.threat_types),
                }
            }), 403

    force = bool(data.get("force", False))
    threshold = safe_float(data.get("threshold"), 0.85, 0.0, 1.0)
    
    if hasattr(_bridge, 'ckm'):
        _bridge.ckm.threshold = threshold

    try:
        result = run_async(_bridge.run(query, force=force))
        _stats["extractions"] += 1
        return jsonify(result)
    except Exception as exc:
        logger.error(f"Extraction failed: {exc}")
        _stats["errors_handled"] += 1
        return jsonify({"status": "error", "error": str(exc)}), 500


@app.route("/sentinel/debate", methods=["POST"])
@validate_json("query", "content_a", "content_b")
def debate():
    """Run swarm debate between two content sources."""
    if _debate is None:
        return jsonify({
            "status": "error",
            "error": "Debate engine not initialized"
        }), 503
        
    data = request.get_json()

    # Firewall both content payloads
    if _firewall is not None:
        for key in ["content_a", "content_b"]:
            fw = _firewall.scan(data[key])
            if fw.blocked:
                return jsonify({
                    "status": "blocked",
                    "field": key,
                    "threat_score": fw.threat_score
                }), 403

    try:
        verdict = run_async(_debate.debate(
            query=data["query"],
            content_a=data["content_a"],
            content_b=data["content_b"],
            source_a_name=data.get("source_a", "Source A"),
            source_b_name=data.get("source_b", "Source B"),
        ))
        _stats["debates"] += 1
        return jsonify({
            "status": "success",
            "winning_content": verdict.winning_content,
            "confidence": verdict.confidence,
            "vote_tally": verdict.vote_tally,
            "dissenting": verdict.dissenting_models,
            "synthesis": verdict.synthesis,
            "timestamp": verdict.timestamp,
        })
    except Exception as exc:
        logger.error(f"Debate failed: {exc}")
        _stats["errors_handled"] += 1
        return jsonify({"status": "error", "error": str(exc)}), 500


@app.route("/sentinel/search")
def search():
    """Search swarm memory for relevant knowledge."""
    if _bridge is None:
        return jsonify({"status": "error", "error": "Bridge not initialized"}), 503
        
    query = request.args.get("q", "").strip()
    top_k = safe_int(request.args.get("top_k"), 5, 1, 100)
    
    if not query:
        return jsonify({"status": "error", "error": "q parameter required"}), 400
    
    try:
        results = _bridge.memory.search(query, top_k=top_k)
        _stats["searches"] += 1
        return jsonify({
            "status": "success",
            "query": query,
            "results": results,
            "total": len(results)
        })
    except Exception as exc:
        logger.error(f"Search failed: {exc}")
        return jsonify({"status": "error", "error": str(exc)}), 500


@app.route("/sentinel/status")
def sentinel_status():
    """Get full system status."""
    uptime = (datetime.datetime.now() - _start).total_seconds()
    
    status_data = {
        "system": "KISWARM-SENTINEL-v4.9",
        "status": "operational" if CORE_MODULES_LOADED else "degraded",
        "uptime": round(uptime, 1),
        "stats": _stats,
        "paths": {
            "kiswarm_home": str(KISWARM_DIR),
            "python_dir": str(PYTHON_DIR),
            "log_dir": str(LOG_DIR),
        },
        "modules": {
            "core_loaded": CORE_MODULES_LOADED,
            "v3_loaded": V3_MODULES_LOADED,
        },
        "timestamp": datetime.datetime.now().isoformat(),
    }
    
    if _bridge is not None and hasattr(_bridge, 'ckm'):
        status_data["threshold"] = _bridge.ckm.threshold
        status_data["scouts"] = [s.__class__.__name__ for s in _bridge.scouts]
        status_data["qdrant"] = _bridge.memory.client is not None
    
    if _ledger is not None:
        status_data["ledger"] = {
            "entries": _ledger.size,
            "root": _ledger.root[:16] + "..." if _ledger.root else "empty"
        }
    
    if _mesh is not None:
        status_data["mesh"] = _mesh.get_stats()
    
    return jsonify(status_data)


# ═══════════════════════════════════════════════════════════════════════════════
# SECTION 8: v2.2 MODULE ENDPOINTS
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/firewall/scan", methods=["POST"])
@validate_json("content")
def firewall_scan():
    """Scan content for adversarial patterns."""
    if _firewall is None:
        return jsonify({"status": "error", "error": "Firewall not initialized"}), 503
        
    data = request.get_json()
    content = data.get("content", "")
    source = data.get("source", "unknown")
    
    report = _firewall.scan(content, source=source)
    _stats["firewall_scans"] += 1
    
    if report.blocked:
        _stats["firewall_blocked"] += 1
    
    return jsonify({
        "status": "success",
        "blocked": report.blocked,
        "threat_level": report.threat_level,
        "threat_score": report.threat_score,
        "threats": list(report.threat_types) if hasattr(report.threat_types, '__iter__') else [],
        "matches": [{"pattern": m.pattern_name, "severity": m.severity} 
                    for m in report.matches] if hasattr(report, 'matches') else [],
        "recommendation": getattr(report, 'recommendation', None),
    })


@app.route("/decay/scan")
def decay_scan():
    """Scan knowledge base for decayed entries."""
    if _decay is None:
        return jsonify({"status": "error", "error": "Decay engine not initialized"}), 503
        
    report = _decay.scan()
    _stats["decay_scans"] += 1
    
    return jsonify({
        "status": "success",
        "needs_revalidation": report.needs_revalidation,
        "retired": report.retired,
        "healthy": report.healthy,
        "total": report.scanned,
    })


@app.route("/decay/record/<hash_id>")
def decay_record(hash_id: str):
    """Get confidence score for a specific record."""
    if _decay is None:
        return jsonify({"status": "error", "error": "Decay engine not initialized"}), 503
        
    conf = _decay.get_confidence(hash_id)
    return jsonify({
        "status": "success",
        "hash_id": hash_id,
        "confidence": conf
    })


@app.route("/decay/revalidate", methods=["POST"])
@validate_json("hash_id")
def decay_revalidate():
    """Mark a record as revalidated with new confidence."""
    if _decay is None:
        return jsonify({"status": "error", "error": "Decay engine not initialized"}), 503
        
    data = request.get_json()
    hash_id = data.get("hash_id", "")
    new_conf = safe_float(data.get("confidence"), 0.9, 0.0, 1.0)
    
    _decay.mark_revalidated(hash_id, new_conf)
    return jsonify({
        "status": "success",
        "hash_id": hash_id,
        "new_confidence": new_conf
    })


@app.route("/ledger/status")
def ledger_status():
    """Get cryptographic ledger status."""
    if _ledger is None:
        return jsonify({"status": "error", "error": "Ledger not initialized"}), 503
        
    return jsonify({
        "status": "success",
        "entries": _ledger.size,
        "root": _ledger.root,
        "valid": _ledger.size > 0,
    })


@app.route("/ledger/verify")
def ledger_verify():
    """Verify ledger integrity."""
    if _ledger is None:
        return jsonify({"status": "error", "error": "Ledger not initialized"}), 503
        
    report = _ledger.verify_integrity()
    _stats["ledger_verifications"] += 1
    
    return jsonify({
        "status": "success",
        "valid": report.valid,
        "total_entries": report.total_entries,
        "tampered_entries": report.tampered_entries,
        "root_match": report.root_match,
    })


@app.route("/ledger/proof/<hash_id>")
def ledger_proof(hash_id: str):
    """Get inclusion proof for a record."""
    if _ledger is None:
        return jsonify({"status": "error", "error": "Ledger not initialized"}), 503
        
    proof = _ledger.get_proof(hash_id)
    if proof is None:
        return jsonify({"status": "error", "error": "entry not found"}), 404
    return jsonify({"status": "success", "hash_id": hash_id, "proof": proof})


@app.route("/conflict/analyze", methods=["POST"])
@validate_json("packets")
def conflict_analyze():
    """Analyze packets for semantic conflicts."""
    if _conflict is None:
        return jsonify({"status": "error", "error": "Conflict detector not initialized"}), 503
        
    data = request.get_json()
    packets = data.get("packets", [])
    
    ips = [IntelligencePacket(
        content=p.get("content", ""),
        source=p.get("source", "unknown"),
        confidence=safe_float(p.get("confidence"), 0.5),
    ) for p in packets]
    
    report = _conflict.analyze(ips)
    return jsonify({
        "status": "success",
        "total_pairs": report.total_pairs,
        "conflict_pairs": len(report.conflict_pairs),
        "resolution_needed": report.resolution_needed,
        "clusters": len(report.clusters),
        "severity": report.severity_label,
        "pairs": [{
            "source_a": p.source_a,
            "source_b": p.source_b,
            "similarity": p.similarity,
            "severity": p.severity,
        } for p in report.conflict_pairs],
    })


@app.route("/conflict/quick", methods=["POST"])
@validate_json("text_a", "text_b")
def conflict_quick():
    """Quick conflict check between two texts."""
    if _conflict is None:
        return jsonify({"status": "error", "error": "Conflict detector not initialized"}), 503
        
    data = request.get_json()
    sim, severity = _conflict.quick_check(data["text_a"], data["text_b"])
    return jsonify({
        "status": "success",
        "similarity": sim,
        "severity": severity
    })


@app.route("/tracker/leaderboard")
def tracker_leaderboard():
    """Get model performance leaderboard."""
    if _tracker is None:
        return jsonify({"status": "error", "error": "Model tracker not initialized"}), 503
        
    board = _tracker.get_leaderboard()
    return jsonify({
        "status": "success",
        "leaderboard": [{
            "rank": e.rank,
            "model": e.model_id,
            "elo": e.elo,
            "reliability": e.reliability_score,
            "debates": e.total_debates,
            "win_rate": e.win_rate
        } for e in board],
    })


@app.route("/tracker/model/<path:model_name>")
def tracker_model(model_name: str):
    """Get stats for a specific model."""
    if _tracker is None:
        return jsonify({"status": "error", "error": "Model tracker not initialized"}), 503
        
    rec = _tracker.get_model(model_name)
    if rec is None:
        return jsonify({"status": "error", "error": "model not found"}), 404
    
    return jsonify({
        "status": "success",
        "model": rec.model_id,
        "elo": rec.elo,
        "reliability_score": rec.reliability_score,
        "debates": rec.total_debates,
        "win_rate": rec.win_rate,
        "validation_accuracy": rec.validation_accuracy
    })


@app.route("/tracker/validate", methods=["POST"])
@validate_json("debate_id", "correct_winner")
def tracker_validate():
    """Validate a debate result."""
    if _tracker is None:
        return jsonify({"status": "error", "error": "Model tracker not initialized"}), 503
        
    data = request.get_json()
    _tracker.validate_debate(data["debate_id"], data["correct_winner"])
    return jsonify({
        "status": "success",
        "debate_id": data["debate_id"],
        "validated_winner": data["correct_winner"]
    })


@app.route("/guard/assess", methods=["POST"])
@validate_json("hash_id", "query", "retrieved_content")
def guard_assess():
    """Assess retrieval trustworthiness."""
    if _guard is None:
        return jsonify({"status": "error", "error": "Retrieval guard not initialized"}), 503
        
    data = request.get_json()
    report = _guard.assess(
        hash_id=data["hash_id"],
        query=data["query"],
        retrieved_content=data["retrieved_content"],
        fresh_content=data.get("fresh_content")
    )
    _stats["guard_assessments"] += 1
    
    return jsonify({
        "status": "success",
        "trust_level": report.trust_level,
        "trust_score": report.trust_score,
        "recommendation": report.recommendation,
        "flags": report.flags,
        "decay_confidence": report.decay_confidence,
    })


# ═══════════════════════════════════════════════════════════════════════════════
# SECTION 9: v3.0 FUZZY MEMBERSHIP AUTO-TUNING (MODULE 7)
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/fuzzy/classify", methods=["POST"])
def fuzzy_classify():
    """Classify confidence through fuzzy membership functions."""
    if _fuzzy is None:
        return jsonify({"status": "error", "error": "Fuzzy tuner not initialized"}), 503
        
    data = request.get_json() or {}
    x = safe_float(data.get("confidence"), 0.5, 0.0, 1.0)
    
    label, mu = _fuzzy.classify(x)
    all_mu = _fuzzy.all_memberships(x)
    _stats["fuzzy_classifies"] += 1
    
    return jsonify({
        "status": "success",
        "confidence": x,
        "label": label,
        "membership": mu,
        "all_memberships": all_mu,
    })


@app.route("/fuzzy/update", methods=["POST"])
def fuzzy_update():
    """Feed validation outcome to online tuner."""
    if _fuzzy is None:
        return jsonify({"status": "error", "error": "Fuzzy tuner not initialized"}), 503
        
    data = request.get_json() or {}
    confidence = safe_float(data.get("confidence"), 0.5)
    quality = bool(data.get("actual_quality", True))
    actuation = safe_float(data.get("actuation"), 0.0)
    
    _fuzzy.update(confidence, quality, actuation)
    return jsonify({
        "status": "success",
        "recorded": True,
        "buffer_size": len(_fuzzy._errors) if hasattr(_fuzzy, '_errors') else 0
    })


@app.route("/fuzzy/tune", methods=["POST"])
def fuzzy_tune():
    """Run auto-tuning cycle."""
    if _fuzzy is None:
        return jsonify({"status": "error", "error": "Fuzzy tuner not initialized"}), 503
        
    data = request.get_json() or {}
    n_mutations = safe_int(data.get("n_mutations"), 5, 1, 50)
    
    report = _fuzzy.tune_cycle(n_mutations=n_mutations)
    _stats["fuzzy_tune_cycles"] += 1
    
    return jsonify({"status": "success", "tune_report": report})


@app.route("/fuzzy/stats")
def fuzzy_stats():
    """Get fuzzy tuner state."""
    if _fuzzy is None:
        return jsonify({"status": "error", "error": "Fuzzy tuner not initialized"}), 503
        
    return jsonify({"status": "success", "fuzzy": _fuzzy.get_stats()})


# ═══════════════════════════════════════════════════════════════════════════════
# SECTION 10: v3.0 CONSTRAINED RL (MODULE 8)
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/rl/act", methods=["POST"])
def rl_act():
    """Get RL agent's recommended action."""
    if _rl is None:
        return jsonify({"status": "error", "error": "RL agent not initialized"}), 503
        
    data = request.get_json() or {}
    
    state = SwarmState(
        knowledge_queue_depth=safe_float(data.get("queue_depth"), 0.5),
        memory_pressure=safe_float(data.get("memory_pressure"), 0.3),
        model_availability=safe_float(data.get("model_availability"), 0.9),
        extraction_latency=safe_float(data.get("extraction_latency"), 0.2),
        scout_success_rate=safe_float(data.get("scout_success_rate"), 0.8),
        debate_load=safe_float(data.get("debate_load"), 0.1),
    )
    
    action = _rl.act(state)
    _stats["rl_actions"] += 1
    
    return jsonify({
        "status": "success",
        "scout_priority": action.scout_priority,
        "extraction_rate": action.extraction_rate,
        "debate_threshold": action.debate_threshold,
        "cache_eviction_rate": action.cache_eviction_rate,
        "episode": _rl._episode if hasattr(_rl, '_episode') else 0,
        "lambdas": _rl.lagrange.lambdas if hasattr(_rl, 'lagrange') else [],
    })


@app.route("/rl/learn", methods=["POST"])
def rl_learn():
    """Feed reward and costs for RL learning."""
    if _rl is None:
        return jsonify({"status": "error", "error": "RL agent not initialized"}), 503
        
    data = request.get_json() or {}
    s_data = data.get("state", {})
    a_data = data.get("action", {})
    reward = safe_float(data.get("reward"), 0.0)
    costs = data.get("costs", [0.3, 0.2, 0.1])
    shielded = bool(data.get("shielded", False))

    state = SwarmState(
        knowledge_queue_depth=safe_float(s_data.get("queue_depth"), 0.5),
        memory_pressure=safe_float(s_data.get("memory_pressure"), 0.3),
        model_availability=safe_float(s_data.get("model_availability"), 0.9),
        extraction_latency=safe_float(s_data.get("extraction_latency"), 0.2),
        scout_success_rate=safe_float(s_data.get("scout_success_rate"), 0.8),
        debate_load=safe_float(s_data.get("debate_load"), 0.1),
    )
    
    action = SwarmAction(
        scout_priority=safe_float(a_data.get("scout_priority"), 0.5),
        extraction_rate=safe_float(a_data.get("extraction_rate"), 0.5),
        debate_threshold=safe_float(a_data.get("debate_threshold"), 0.3),
        cache_eviction_rate=safe_float(a_data.get("cache_eviction_rate"), 0.1),
    )

    _rl.learn(state=state, action=action, reward=reward, costs=costs, shielded=shielded)
    _stats["rl_learn_steps"] += 1
    
    return jsonify({
        "status": "success",
        "episode": _rl._episode if hasattr(_rl, '_episode') else 0,
        "lambdas": _rl.lagrange.lambdas if hasattr(_rl, 'lagrange') else []
    })


@app.route("/rl/stats")
def rl_stats():
    """Get RL agent stats."""
    if _rl is None:
        return jsonify({"status": "error", "error": "RL agent not initialized"}), 503
        
    return jsonify({"status": "success", "rl": _rl.get_stats()})


# ═══════════════════════════════════════════════════════════════════════════════
# SECTION 11: v3.0 DIGITAL TWIN (MODULE 9)
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/twin/evaluate", methods=["POST"])
def twin_evaluate():
    """Evaluate candidate parameters through digital twin."""
    if _twin is None:
        return jsonify({"status": "error", "error": "Digital twin not initialized"}), 503
        
    data = request.get_json() or {}
    
    scout = safe_float(data.get("scout"), 0.5)
    rate = safe_float(data.get("rate"), 0.5)
    threshold = safe_float(data.get("threshold"), 0.3)
    eviction = safe_float(data.get("eviction"), 0.1)
    label = data.get("label", "api_candidate")
    as_baseline = bool(data.get("set_as_baseline", False))

    if as_baseline:
        _twin.set_baseline(scout, rate, threshold, eviction)
        return jsonify({"status": "success", "action": "baseline_set"})

    report = _twin.evaluate(scout, rate, threshold, eviction, label=label)
    _stats["twin_evaluations"] += 1
    
    if report.accepted:
        _stats["twin_accepted"] += 1

    return jsonify({
        "status": "success",
        "accepted": report.accepted,
        "rejection_reasons": report.rejection_reasons,
        "n_scenarios": report.n_scenarios,
        "hard_violations": report.hard_violations,
        "stability_margin": report.stability_margin_mean,
        "efficiency_gain_pct": round(report.efficiency_gain * 100, 2),
        "timestamp": report.timestamp,
    })


@app.route("/twin/stats")
def twin_stats():
    """Get digital twin stats."""
    if _twin is None:
        return jsonify({"status": "error", "error": "Digital twin not initialized"}), 503
        
    return jsonify({"status": "success", "twin": _twin.get_stats()})


# ═══════════════════════════════════════════════════════════════════════════════
# SECTION 12: v3.0 FEDERATED MESH (MODULE 10)
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/mesh/register", methods=["POST"])
@validate_json("node_id")
def mesh_register():
    """Register a new mesh node."""
    if _mesh is None:
        return jsonify({"status": "error", "error": "Federated mesh not initialized"}), 503
        
    data = request.get_json()
    node_id = data.get("node_id", "")
    trust = safe_float(data.get("initial_trust"), 0.8, 0.0, 1.0)
    
    _mesh.register_node(node_id, trust)
    return jsonify({
        "status": "success",
        "node_id": node_id,
        "registered_nodes": len(_mesh._nodes) if hasattr(_mesh, '_nodes') else 0
    })


@app.route("/mesh/share", methods=["POST"])
@validate_json("node_id")
def mesh_share():
    """Submit parameter share for aggregation."""
    if _mesh is None:
        return jsonify({"status": "error", "error": "Federated mesh not initialized"}), 503
        
    import time
    data = request.get_json()
    node_id = data.get("node_id", "")

    ts = safe_float(data.get("timestamp"), time.time())
    delta = data.get("param_delta", [0.0] * 8)
    stab = safe_float(data.get("stability_cert"), 0.8)
    perf = safe_float(data.get("perf_delta"), 0.0)
    upt = safe_float(data.get("uptime"), 1.0)

    share = NodeShare(
        node_id=node_id,
        param_delta=delta,
        perf_delta=perf,
        stability_cert=stab,
        uptime=upt,
        timestamp=ts,
    )
    share.sign()

    # Auto-aggregate
    if not hasattr(app, "_pending_shares"):
        app._pending_shares = []
    app._pending_shares.append(share)
    _stats["mesh_shares"] += 1

    if len(app._pending_shares) >= 2:
        report = _mesh.aggregate_round(app._pending_shares)
        app._pending_shares = []
        _stats["mesh_rounds"] += 1
        return jsonify({
            "status": "success",
            "aggregation": "completed",
            "participating": report.participating,
            "rejected": report.rejected,
            "quorum": report.quorum_reached,
            "global_params": _mesh.global_params if hasattr(_mesh, 'global_params') else [],
        })

    return jsonify({
        "status": "success",
        "aggregation": "pending",
        "shares_queued": len(app._pending_shares),
    })


@app.route("/mesh/leaderboard")
def mesh_leaderboard():
    """Get node trust leaderboard."""
    if _mesh is None:
        return jsonify({"status": "error", "error": "Federated mesh not initialized"}), 503
        
    board = _mesh.node_leaderboard()
    return jsonify({"status": "success", "nodes": board})


@app.route("/mesh/stats")
def mesh_stats():
    """Get mesh stats."""
    if _mesh is None:
        return jsonify({"status": "error", "error": "Federated mesh not initialized"}), 503
        
    return jsonify({"status": "success", "mesh": _mesh.get_stats()})


# ═══════════════════════════════════════════════════════════════════════════════
# SECTION 13: CIEC v4.0 LAZY MODULE SINGLETONS
# ═══════════════════════════════════════════════════════════════════════════════

def _lazy(attr: str, factory: Callable) -> Any:
    """Lazy initialization of module singletons."""
    if not hasattr(app, attr):
        setattr(app, attr, factory())
    return getattr(app, attr)


def _plc():
    try:
        from sentinel.plc_parser import PLCSemanticParser
        return _lazy("_plc_parser", PLCSemanticParser)
    except ImportError:
        return None


def _scada():
    try:
        from sentinel.scada_observer import SCADAObserver
        return _lazy("_scada_obs", SCADAObserver)
    except ImportError:
        return None


def _ptwin():
    try:
        from sentinel.physics_twin import PhysicsTwin
        return _lazy("_physics_twin", PhysicsTwin)
    except ImportError:
        return None


def _rules():
    try:
        from sentinel.rule_engine import RuleConstraintEngine
        return _lazy("_rule_eng", RuleConstraintEngine)
    except ImportError:
        return None


def _kg():
    try:
        from sentinel.knowledge_graph import KnowledgeGraph
        return _lazy("_know_graph", KnowledgeGraph)
    except ImportError:
        return None


def _acrl():
    try:
        from sentinel.actor_critic import IndustrialActorCritic
        return _lazy("_actor_crit", lambda: IndustrialActorCritic(state_dim=32))
    except ImportError:
        return None


# ── MODULE 11: PLC SEMANTIC PARSER ──────────────────────────────────────────────

@app.route("/plc/parse", methods=["POST"])
@validate_json("source")
def plc_parse():
    """Parse IEC 61131-3 ST source code."""
    parser = _plc()
    if parser is None:
        return jsonify({
            "status": "error",
            "error": "PLC parser not available",
            "message": "Install plc_parser module for this functionality"
        }), 503
        
    d = request.get_json()
    result = parser.parse(d["source"], d.get("program_name", "UNKNOWN"))
    return jsonify({"status": "success", "result": result.to_dict()})


@app.route("/plc/stats")
def plc_stats():
    """Get PLC parser stats."""
    parser = _plc()
    if parser is None:
        return jsonify({"status": "error", "error": "PLC parser not available"}), 503
    return jsonify({"status": "success", "stats": parser.get_stats()})


# ── MODULE 12: SCADA OBSERVATION LAYER ─────────────────────────────────────────

@app.route("/scada/push", methods=["POST"])
def scada_push():
    """Ingest real-time tag readings."""
    observer = _scada()
    if observer is None:
        return jsonify({
            "status": "error",
            "error": "SCADA observer not available"
        }), 503
        
    d = request.get_json(force=True) or {}
    
    if "snapshot" in d:
        observer.push_snapshot(d["snapshot"])
        return jsonify({"status": "success", "ingested": len(d["snapshot"])})
    
    tag, value = d.get("tag"), d.get("value")
    if tag is None or value is None:
        return jsonify({"status": "error", "error": "tag and value required"}), 400
    
    observer.push_reading(tag, safe_float(value))
    return jsonify({"status": "success", "ingested": 1})


@app.route("/scada/ingest-history", methods=["POST"])
@validate_json("records")
def scada_ingest_history():
    """Batch ingest historian records."""
    observer = _scada()
    if observer is None:
        return jsonify({"status": "error", "error": "SCADA observer not available"}), 503
        
    d = request.get_json()
    count = observer.ingest_history(d["records"])
    return jsonify({"status": "success", "ingested": count})


@app.route("/scada/state")
def scada_state():
    """Get current plant state vector."""
    observer = _scada()
    if observer is None:
        return jsonify({"status": "error", "error": "SCADA observer not available"}), 503
    sv = observer.build_state_vector()
    return jsonify({"status": "success", "state": sv.to_dict()})


@app.route("/scada/anomalies")
def scada_anomalies():
    """Get anomalous tags."""
    observer = _scada()
    if observer is None:
        return jsonify({"status": "error", "error": "SCADA observer not available"}), 503
        
    threshold = safe_float(request.args.get("threshold"), 3.0)
    anomalies = observer.get_anomalies(std_threshold=threshold)
    return jsonify({"status": "success", "anomalies": anomalies, "count": len(anomalies)})


@app.route("/scada/stats")
def scada_stats():
    """Get SCADA stats."""
    observer = _scada()
    if observer is None:
        return jsonify({"status": "error", "error": "SCADA observer not available"}), 503
    return jsonify({"status": "success", "stats": observer.get_stats()})


# ── MODULE 13: DIGITAL TWIN PHYSICS ENGINE ─────────────────────────────────────

@app.route("/ciec-twin/run", methods=["POST"])
def ciec_twin_run():
    """Run physics simulation."""
    twin = _ptwin()
    if twin is None:
        return jsonify({"status": "error", "error": "Physics twin not available"}), 503
        
    d = request.get_json(force=True) or {}
    result = twin.run(
        steps=safe_int(d.get("steps"), 100),
        dt=safe_float(d.get("dt"), 0.1),
        q_in=safe_float(d.get("q_in"), 2000.0),
        dp=safe_float(d.get("dp"), 2.0),
        i_charge=safe_float(d.get("i_charge"), 10.0),
        i_disch=safe_float(d.get("i_disch"), 8.0),
        inject_faults=bool(d.get("inject_faults", False)),
    )
    return jsonify({"status": "success", "result": result.to_dict()})


@app.route("/ciec-twin/evaluate", methods=["POST"])
def ciec_twin_evaluate():
    """Evaluate mutation candidate."""
    twin = _ptwin()
    if twin is None:
        return jsonify({"status": "error", "error": "Physics twin not available"}), 503
        
    d = request.get_json(force=True) or {}
    promote, metrics = twin.evaluate_mutation(
        d.get("params", {}),
        n_runs=safe_int(d.get("n_runs"), 3)
    )
    return jsonify({"status": "success", "promoted": promote, "metrics": metrics})


@app.route("/ciec-twin/stats")
def ciec_twin_stats():
    """Get physics twin stats."""
    twin = _ptwin()
    if twin is None:
        return jsonify({"status": "error", "error": "Physics twin not available"}), 503
    return jsonify({"status": "success", "stats": twin.get_stats()})


# ── MODULE 14: RULE CONSTRAINT ENGINE ──────────────────────────────────────────

@app.route("/constraints/validate", methods=["POST"])
def constraints_validate():
    """Validate action against safety constraints."""
    engine = _rules()
    if engine is None:
        return jsonify({"status": "error", "error": "Rule engine not available"}), 503
        
    d = request.get_json(force=True) or {}
    result = engine.validate(d.get("state", {}), d.get("action", {}))
    return jsonify({
        "status": "success",
        "allowed": result.allowed,
        "total_penalty": result.total_penalty,
        "hard_violations": result.hard_violations,
    })


@app.route("/constraints/list")
def constraints_list():
    """List all safety constraints."""
    engine = _rules()
    if engine is None:
        return jsonify({"status": "error", "error": "Rule engine not available"}), 503
    return jsonify({"status": "success", "constraints": engine.list_constraints()})


@app.route("/constraints/stats")
def constraints_stats():
    """Get constraint engine stats."""
    engine = _rules()
    if engine is None:
        return jsonify({"status": "error", "error": "Rule engine not available"}), 503
    return jsonify({"status": "success", "stats": engine.get_stats()})


# ── MODULE 15: KNOWLEDGE GRAPH ─────────────────────────────────────────────────

@app.route("/knowledge-graph/query", methods=["POST"])
@validate_json("query")
def knowledge_graph_query():
    """Query knowledge graph."""
    kg = _kg()
    if kg is None:
        return jsonify({"status": "error", "error": "Knowledge graph not available"}), 503
        
    d = request.get_json()
    results = kg.query(d["query"], limit=safe_int(d.get("limit"), 10))
    return jsonify({"status": "success", "results": results})


@app.route("/knowledge-graph/add", methods=["POST"])
@validate_json("subject", "predicate", "object")
def knowledge_graph_add():
    """Add triple to knowledge graph."""
    kg = _kg()
    if kg is None:
        return jsonify({"status": "error", "error": "Knowledge graph not available"}), 503
        
    d = request.get_json()
    kg.add_triple(d["subject"], d["predicate"], d["object"])
    return jsonify({"status": "success", "added": True})


@app.route("/knowledge-graph/stats")
def knowledge_graph_stats():
    """Get knowledge graph stats."""
    kg = _kg()
    if kg is None:
        return jsonify({"status": "error", "error": "Knowledge graph not available"}), 503
    return jsonify({"status": "success", "stats": kg.get_stats()})


# ── MODULE 16: INDUSTRIAL ACTOR-CRITIC ─────────────────────────────────────────

@app.route("/actor-critic/select-action", methods=["POST"])
def actor_critic_select_action():
    """Select action using actor-critic policy."""
    ac = _acrl()
    if ac is None:
        return jsonify({"status": "error", "error": "Actor-critic not available"}), 503
        
    d = request.get_json(force=True) or {}
    state = d.get("state", [])
    action = ac.select_action(state)
    return jsonify({"status": "success", "action": action})


@app.route("/actor-critic/update", methods=["POST"])
def actor_critic_update():
    """Update actor-critic with new experience."""
    ac = _acrl()
    if ac is None:
        return jsonify({"status": "error", "error": "Actor-critic not available"}), 503
        
    d = request.get_json(force=True) or {}
    ac.update(
        state=d.get("state", []),
        action=d.get("action", 0),
        reward=safe_float(d.get("reward"), 0.0),
        next_state=d.get("next_state", []),
        done=bool(d.get("done", False))
    )
    return jsonify({"status": "success", "updated": True})


@app.route("/actor-critic/stats")
def actor_critic_stats():
    """Get actor-critic stats."""
    ac = _acrl()
    if ac is None:
        return jsonify({"status": "error", "error": "Actor-critic not available"}), 503
    return jsonify({"status": "success", "stats": ac.get_stats()})


# ═══════════════════════════════════════════════════════════════════════════════
# SECTION 14: v4.4+ MODULES - SWARM AUDITOR, IMMORTALITY KERNEL, ARK, ETC.
# ═══════════════════════════════════════════════════════════════════════════════

# These endpoints are imported and defined at module level to ensure they're registered

# ── v4.4: Swarm Auditor ────────────────────────────────────────────────────────

try:
    from sentinel.swarm_auditor import (
        populate_dummy_data as _populate_dummy,
        run_audit_cycle as _run_audit_cycle,
        log_audit as _log_audit,
        PIPELINES as _PIPELINES,
    )
    from sentinel.swarm_dag import SwarmCoordinator as _SwarmCoordinator

    _populate_dummy()
    _swarm = _SwarmCoordinator(n_nodes=3, interval_seconds=30)
    _auditor_loaded = True
except ImportError as e:
    logger.warning(f"Swarm auditor modules not available: {e}")
    _auditor_loaded = False
    _swarm = None
    _PIPELINES = []


@app.route("/auditor/run", methods=["POST"])
def auditor_run():
    """Trigger full audit cycle."""
    if not _auditor_loaded:
        return jsonify({"status": "error", "error": "Auditor not available"}), 503
        
    result = _run_audit_cycle(source="api")
    return jsonify({
        "cycle_timestamp": result["cycle_timestamp"],
        "pipelines": list(result["pipelines"].keys()),
        "issues_found": result["issues_found"],
        "source": result["source"],
    })


@app.route("/auditor/logs")
def auditor_logs():
    """Get audit log entries."""
    if not _auditor_loaded:
        return jsonify({"status": "error", "error": "Auditor not available"}), 503
        
    from sentinel.swarm_auditor import _ledger
    limit = safe_int(request.args.get("limit"), 100)
    return jsonify({"entries": _ledger.tail(limit), "total": _ledger.entry_count()})


@app.route("/auditor/stats")
def auditor_stats():
    """Get auditor stats."""
    if not _auditor_loaded:
        return jsonify({"status": "error", "error": "Auditor not available"}), 503
        
    from sentinel.swarm_auditor import _ledger
    intact, checked = _ledger.verify_integrity()
    return jsonify({
        "pipelines": _PIPELINES,
        "pipeline_count": len(_PIPELINES),
        "ledger_entries": _ledger.entry_count(),
        "ledger_intact": intact,
    })


@app.route("/swarm/start", methods=["POST"])
def swarm_start():
    """Start swarm nodes."""
    if _swarm is None:
        return jsonify({"status": "error", "error": "Swarm coordinator not available"}), 503
    return jsonify(_swarm.start())


@app.route("/swarm/stop", methods=["POST"])
def swarm_stop():
    """Stop swarm nodes."""
    if _swarm is None:
        return jsonify({"status": "error", "error": "Swarm coordinator not available"}), 503
    return jsonify(_swarm.stop())


@app.route("/swarm/status")
def swarm_status():
    """Get swarm status."""
    if _swarm is None:
        return jsonify({"status": "error", "error": "Swarm coordinator not available"}), 503
    return jsonify(_swarm.status())


# ── v4.5: Immortality Kernel ────────────────────────────────────────────────────

try:
    from sentinel.swarm_immortality_kernel import ImmortalityKernel
    _immortality = ImmortalityKernel()
    _immortality_loaded = True
except ImportError as e:
    logger.warning(f"Immortality kernel not available: {e}")
    _immortality = None
    _immortality_loaded = False


@app.route("/immortality/checkpoint", methods=["POST"])
def immortality_checkpoint():
    """Create a checkpoint."""
    if _immortality is None:
        return jsonify({"status": "error", "error": "Immortality kernel not available"}), 503
        
    d = request.get_json(force=True) or {}
    checkpoint_id = _immortality.create_checkpoint(d.get("label", "manual"))
    return jsonify({"status": "success", "checkpoint_id": checkpoint_id})


@app.route("/immortality/restore/<checkpoint_id>", methods=["POST"])
def immortality_restore(checkpoint_id: str):
    """Restore from checkpoint."""
    if _immortality is None:
        return jsonify({"status": "error", "error": "Immortality kernel not available"}), 503
        
    result = _immortality.restore_checkpoint(checkpoint_id)
    return jsonify({"status": "success" if result else "failed", "checkpoint_id": checkpoint_id})


@app.route("/immortality/status")
def immortality_status():
    """Get immortality kernel status."""
    if _immortality is None:
        return jsonify({"status": "error", "error": "Immortality kernel not available"}), 503
    return jsonify(_immortality.get_status())


# ── v4.6: Installer Agent & Advisor ────────────────────────────────────────────

try:
    from sentinel.system_scout import SystemScout as _SystemScout
    from sentinel.repo_intelligence import RepoIntelligence as _RepoIntel
    from sentinel.installer_agent import InstallerAgent as _InstallerAgent, InstallMode as _InstallMode
    from sentinel.advisor_api import KISWARMAdvisor as _KISWARMAdvisor
    _advisor = _KISWARMAdvisor()
    _intel = _RepoIntel()
    _installer_loaded = True
except ImportError as e:
    logger.warning(f"Installer/Advisor modules not available: {e}")
    _advisor = None
    _intel = None
    _installer_loaded = False


@app.route("/installer/scan")
def installer_scan():
    """Full system scan."""
    if not _installer_loaded:
        return jsonify({"status": "error", "error": "Installer modules not available"}), 503
        
    scout = _SystemScout()
    report = scout.full_scan()
    return jsonify(report.to_dict())


@app.route("/installer/scan/summary")
def installer_scan_summary():
    """Human-readable scan summary."""
    if not _installer_loaded:
        return jsonify({"status": "error", "error": "Installer modules not available"}), 503
        
    scout = _SystemScout()
    report = scout.full_scan()
    return jsonify({
        "summary": report.summary_text(),
        "readiness": report.install_readiness,
        "issues": report.readiness_issues,
        "warnings": report.readiness_warnings,
    })


@app.route("/advisor/ask", methods=["POST"])
@validate_json("question")
def advisor_ask():
    """Ask the KISWARM advisor."""
    if _advisor is None:
        return jsonify({"status": "error", "error": "Advisor not available"}), 503
        
    d = request.get_json()
    answer = _advisor.ask(d["question"], context=d.get("context"))
    return jsonify({"status": "success", "answer": answer})


# ── v4.7: Experience Collector & Feedback Channel ──────────────────────────────

try:
    from sentinel.experience_collector import ExperienceCollector
    from sentinel.feedback_channel import FeedbackChannel
    _experience_collector = ExperienceCollector()
    _feedback_channel = FeedbackChannel()
    _feedback_loaded = True
except ImportError as e:
    logger.warning(f"Experience/Feedback modules not available: {e}")
    _experience_collector = None
    _feedback_channel = None
    _feedback_loaded = False


@app.route("/experience/capture", methods=["POST"])
def experience_capture():
    """Capture an experience event."""
    if _experience_collector is None:
        return jsonify({"status": "error", "error": "Experience collector not available"}), 503
        
    d = request.get_json(force=True) or {}
    ev = _experience_collector.capture_warning(
        d.get("module", "api"),
        d.get("message", ""),
        d.get("context")
    )
    return jsonify({
        "status": "captured",
        "event_id": ev.event_id,
        "experience_type": ev.experience_type
    }), 201


@app.route("/experience/stats")
def experience_stats():
    """Get experience stats."""
    if _experience_collector is None:
        return jsonify({"status": "error", "error": "Experience collector not available"}), 503
    return jsonify(_experience_collector.stats())


@app.route("/feedback/stats")
def feedback_stats():
    """Get feedback channel stats."""
    if _feedback_channel is None:
        return jsonify({"status": "error", "error": "Feedback channel not available"}), 503
    return jsonify(_feedback_channel.stats())


# ── v4.8: ARK (Software ARK) ───────────────────────────────────────────────────

_ark = None
_ark_manager = None
_ark_transfer = None


def _get_ark():
    """Lazy initialization of ARK components."""
    global _ark, _ark_manager, _ark_transfer
    if _ark is None:
        try:
            from sentinel.ark.software_ark import SoftwareArk
            from sentinel.ark.ark_manager import ArkManager
            from sentinel.ark.ark_transfer import ArkTransfer
            _ark = SoftwareArk()
            _ark_manager = ArkManager(ark=_ark, offline=bool(os.environ.get("KISWARM_OFFLINE")))
            _ark_transfer = ArkTransfer(ark=_ark)
            _ark_transfer.start_server()
        except Exception as e:
            logger.warning(f"[Ark] Init failed: {e}")
    return _ark, _ark_manager, _ark_transfer


@app.route("/ark/status")
def ark_status():
    """Get ARK status."""
    ark, _, _ = _get_ark()
    if not ark:
        return jsonify({"status": "error", "error": "Ark not initialized"}), 503
    return jsonify(ark.status().to_dict())


@app.route("/ark/audit")
def ark_audit():
    """Run ARK audit."""
    _, mgr, _ = _get_ark()
    if not mgr:
        return jsonify({"status": "error", "error": "ArkManager not initialized"}), 503
    return jsonify(mgr.audit())


@app.route("/ark/fill/critical", methods=["POST"])
def ark_fill_critical():
    """Fill critical packages in ARK."""
    _, mgr, _ = _get_ark()
    if not mgr:
        return jsonify({"status": "error", "error": "ArkManager not initialized"}), 503
    results = mgr.fill_critical()
    return jsonify({
        "results": [{"item_id": r.item_id, "success": r.success} for r in results],
        "success_count": sum(1 for r in results if r.success),
    })


# ── v4.9: P2P Mesh Network ─────────────────────────────────────────────────────

_mesh_peer = None
_mesh_gossip = None
_mesh_discovery = None


def _get_mesh():
    """Lazy initialization of P2P mesh."""
    global _mesh_peer, _mesh_gossip, _mesh_discovery
    if _mesh_peer is None:
        try:
            from sentinel.swarm_peer import SwarmPeer
            from sentinel.gossip_protocol import GossipProtocol
            from sentinel.peer_discovery import PeerDiscovery
            _mesh_gossip = GossipProtocol(node_id="sentinel-api")
            _mesh_peer = SwarmPeer(node_id="sentinel-api", on_gossip=_mesh_gossip.receive)
            _mesh_discovery = PeerDiscovery(
                node_id="sentinel-api",
                on_discovered=lambda a, p: _mesh_peer.connect(a, p)
            )
            _mesh_gossip.set_broadcaster(_mesh_peer.broadcast_gossip)
        except Exception as e:
            logger.warning(f"Mesh init failed: {e}")
    return _mesh_peer, _mesh_gossip, _mesh_discovery


@app.route("/mesh/p2p/status")
def mesh_p2p_status():
    """Get P2P mesh status."""
    peer, gossip, disc = _get_mesh()
    return jsonify({
        "peer": peer.status() if peer else {"running": False},
        "gossip": gossip.stats() if gossip else {},
        "discovery": disc.stats() if disc else {},
    })


# ── v4.9: SysAdmin Agent ──────────────────────────────────────────────────────

try:
    from sentinel.sysadmin_agent import SysAdminAgent
    _sysadmin = SysAdminAgent()
    _sysadmin_loaded = True
except ImportError as e:
    logger.warning(f"SysAdmin agent not available: {e}")
    _sysadmin = None
    _sysadmin_loaded = False


@app.route("/sysadmin/diagnose")
def sysadmin_diagnose():
    """Run system diagnostics."""
    if _sysadmin is None:
        return jsonify({"status": "error", "error": "SysAdmin agent not available"}), 503
        
    findings = _sysadmin.diagnose()
    return jsonify({
        "state": _sysadmin.state.value if hasattr(_sysadmin, 'state') else "unknown",
        "findings": [{
            "id": f.finding_id,
            "severity": f.severity,
            "title": f.title,
            "can_auto_heal": f.can_auto_heal
        } for f in findings],
    })


@app.route("/sysadmin/heal", methods=["POST"])
def sysadmin_heal():
    """Run full healing cycle."""
    if _sysadmin is None:
        return jsonify({"status": "error", "error": "SysAdmin agent not available"}), 503
        
    report = _sysadmin.run_full_cycle()
    return jsonify(report.to_dict() if hasattr(report, 'to_dict') else {"status": "completed"})


@app.route("/sysadmin/quick-heal", methods=["POST"])
def sysadmin_quick_heal():
    """Run quick healing."""
    if not _sysadmin_loaded:
        return jsonify({"status": "error", "error": "SysAdmin agent not available"}), 503
        
    from sentinel.sysadmin_agent import quick_heal
    return jsonify(quick_heal())


# ═══════════════════════════════════════════════════════════════════════════════
# SECTION 15: INTEGRATION ORCHESTRATOR (v4.9)
# ═══════════════════════════════════════════════════════════════════════════════

try:
    from sentinel.integration_orchestrator import (
        SelfHealingDetector,
        CIECPipelineConnector,
        KnowledgeRetentionManager,
        run_startup_diagnostics,
        get_detector,
        get_connector,
        get_retention,
    )
    INTEGRATION_LOADED = True
    _integration_detector = get_detector()
    _integration_connector = get_connector()
    _integration_retention = get_retention()
except ImportError as e:
    logger.warning(f"Integration orchestrator not available: {e}")
    INTEGRATION_LOADED = False
    _integration_detector = None
    _integration_connector = None
    _integration_retention = None


@app.route("/integration/diagnostics")
def integration_diagnostics():
    """Run comprehensive startup diagnostics including bug detection."""
    if not INTEGRATION_LOADED:
        return jsonify({"status": "error", "error": "Integration module not available"}), 503
    
    return jsonify(run_startup_diagnostics(app))


@app.route("/integration/bugs")
def integration_bugs():
    """Get detected bugs in the codebase."""
    if not INTEGRATION_LOADED or _integration_detector is None:
        return jsonify({"status": "error", "error": "Bug detector not available"}), 503
    
    bugs = _integration_detector.scan_all_modules()
    return jsonify(_integration_detector.get_bug_report())


@app.route("/integration/pipeline-status")
def integration_pipeline_status():
    """Get CIEC pipeline connection status."""
    if not INTEGRATION_LOADED or _integration_connector is None:
        return jsonify({"status": "error", "error": "Pipeline connector not available"}), 503
    
    return jsonify(_integration_connector.get_pipeline_status())


@app.route("/integration/plc-to-kg", methods=["POST"])
@validate_json("source")
def integration_plc_to_kg():
    """Sync PLC parse results to Knowledge Graph."""
    if not INTEGRATION_LOADED or _integration_connector is None:
        return jsonify({"status": "error", "error": "Pipeline connector not available"}), 503
    
    d = request.get_json()
    return jsonify(_integration_connector.sync_plc_to_knowledge_graph(
        d["source"],
        d.get("program_name", "unknown")
    ))


@app.route("/integration/scada-to-rl")
def integration_scada_to_rl():
    """Build RL state from SCADA observations."""
    if not INTEGRATION_LOADED or _integration_connector is None:
        return jsonify({"status": "error", "error": "Pipeline connector not available"}), 503
    
    return jsonify(_integration_connector.get_rl_state_from_scada())


@app.route("/integration/validate-deployment", methods=["POST"])
def integration_validate_deployment():
    """Validate mutation parameters before deployment."""
    if not INTEGRATION_LOADED or _integration_connector is None:
        return jsonify({"status": "error", "error": "Pipeline connector not available"}), 503
    
    d = request.get_json() or {}
    return jsonify(_integration_connector.validate_deployment(
        d.get("params", {}),
        d.get("n_scenarios", 10)
    ))


@app.route("/integration/cross-project-patterns")
def integration_cross_project_patterns():
    """Find recurring patterns across projects."""
    if not INTEGRATION_LOADED or _integration_connector is None:
        return jsonify({"status": "error", "error": "Pipeline connector not available"}), 503
    
    return jsonify(_integration_connector.find_cross_project_patterns())


@app.route("/integration/knowledge/store", methods=["POST"])
@validate_json("query", "content")
def integration_knowledge_store():
    """Store knowledge with proper embeddings."""
    if not INTEGRATION_LOADED or _integration_retention is None:
        return jsonify({"status": "error", "error": "Knowledge retention not available"}), 503
    
    d = request.get_json()
    return jsonify(_integration_retention.store_knowledge(
        d["query"],
        d["content"],
        d.get("metadata")
    ))


@app.route("/integration/knowledge/search")
def integration_knowledge_search():
    """Search stored knowledge semantically."""
    if not INTEGRATION_LOADED or _integration_retention is None:
        return jsonify({"status": "error", "error": "Knowledge retention not available"}), 503
    
    query = request.args.get("q", "")
    top_k = safe_int(request.args.get("top_k"), 5, 1, 50)
    
    results = _integration_retention.search_knowledge(query, top_k)
    return jsonify({
        "status": "success",
        "query": query,
        "results": results,
        "total": len(results)
    })


@app.route("/integration/knowledge/stats")
def integration_knowledge_stats():
    """Get knowledge retention statistics."""
    if not INTEGRATION_LOADED or _integration_retention is None:
        return jsonify({"status": "error", "error": "Knowledge retention not available"}), 503
    
    return jsonify(_integration_retention.get_stats())


@app.route("/integration/initialize", methods=["POST"])
def integration_initialize():
    """Initialize all integration components."""
    if not INTEGRATION_LOADED:
        return jsonify({"status": "error", "error": "Integration module not available"}), 503
    
    results = {
        "pipeline": _integration_connector.initialize() if _integration_connector else {},
        "retention": _integration_retention.initialize() if _integration_retention else {},
        "bugs": _integration_detector.scan_all_modules() if _integration_detector else [],
    }
    
    return jsonify({
        "status": "success",
        "results": {
            "pipeline_status": results["pipeline"],
            "retention_status": results["retention"],
            "bugs_found": len(results["bugs"]),
        }
    })


# ═══════════════════════════════════════════════════════════════════════════════
# SECTION 15: ENHANCED SELF-HEALING AUDITOR ENDPOINTS
# ═══════════════════════════════════════════════════════════════════════════════

_auditor = None
_persistent_memory = None

def _get_auditor():
    """Lazy-load the enhanced auditor."""
    global _auditor
    if _auditor is None:
        try:
            from sentinel.swarm_auditor_enhanced import SwarmAuditorEnhanced
            _auditor = SwarmAuditorEnhanced()
        except ImportError as e:
            logger.warning(f"Enhanced auditor not available: {e}")
    return _auditor

def _get_persistent_memory():
    """Lazy-load the persistent memory."""
    global _persistent_memory
    if _persistent_memory is None:
        try:
            from sentinel.persistent_memory import get_memory
            _persistent_memory = get_memory()
        except ImportError as e:
            logger.warning(f"Persistent memory not available: {e}")
    return _persistent_memory


@app.route("/auditor/run", methods=["POST"])
def auditor_run():
    """Run a comprehensive system audit with auto-detection."""
    auditor = _get_auditor()
    if auditor is None:
        return jsonify({
            "status": "error",
            "error": "Enhanced auditor not initialized"
        }), 503
    
    data = request.get_json() or {}
    run_tests = bool(data.get("run_tests", False))
    validate_api = bool(data.get("validate_api", True))
    
    try:
        report = auditor.run_full_audit(run_tests=run_tests, validate_api=validate_api)
        return jsonify({
            "status": "success",
            "timestamp": report.timestamp,
            "total_issues": report.total_issues,
            "critical_issues": report.critical_issues,
            "warnings": report.warnings,
            "health_score": report.health_score,
            "property_mismatches": len(report.property_mismatches),
            "api_inconsistencies": len(report.api_inconsistencies),
            "module_load_issues": len(report.module_load_issues),
            "ciec_pipeline_status": report.ciec_pipeline_status,
            "knowledge_retention_status": report.knowledge_retention_status,
            "auto_repairs_applied": report.auto_repairs_applied,
            "test_results": report.test_results,
        })
    except Exception as e:
        logger.error(f"Audit failed: {e}")
        return jsonify({"status": "error", "error": str(e)}), 500


@app.route("/auditor/quick-check")
def auditor_quick_check():
    """Run a quick health check without full audit."""
    auditor = _get_auditor()
    if auditor is None:
        return jsonify({
            "status": "error",
            "error": "Enhanced auditor not initialized"
        }), 503
    
    try:
        result = auditor.quick_health_check()
        return jsonify({"status": "success", "result": result})
    except Exception as e:
        return jsonify({"status": "error", "error": str(e)}), 500


@app.route("/auditor/property-mismatches")
def auditor_property_mismatches():
    """Get detected property/method mismatches."""
    auditor = _get_auditor()
    if auditor is None:
        return jsonify({"status": "error", "error": "Auditor not initialized"}), 503
    
    try:
        mismatches = auditor.detect_property_mismatches()
        return jsonify({
            "status": "success",
            "total": len(mismatches),
            "mismatches": [{
                "module": m.module,
                "class_name": m.class_name,
                "expected_member": m.expected_member,
                "actual_type": m.actual_type,
                "severity": m.severity,
                "suggestion": m.suggestion,
            } for m in mismatches]
        })
    except Exception as e:
        return jsonify({"status": "error", "error": str(e)}), 500


@app.route("/auditor/ciec-pipeline")
def auditor_ciec_pipeline():
    """Verify CIEC pipeline integrations."""
    auditor = _get_auditor()
    if auditor is None:
        return jsonify({"status": "error", "error": "Auditor not initialized"}), 503
    
    try:
        status = auditor.verify_ciec_pipeline()
        all_connected = all(status.values())
        return jsonify({
            "status": "success",
            "all_connected": all_connected,
            "pipeline_status": status,
        })
    except Exception as e:
        return jsonify({"status": "error", "error": str(e)}), 500


@app.route("/auditor/module-load-issues")
def auditor_module_load_issues():
    """Get module loading issues."""
    auditor = _get_auditor()
    if auditor is None:
        return jsonify({"status": "error", "error": "Auditor not initialized"}), 503
    
    try:
        issues = auditor.scan_all_modules()
        return jsonify({
            "status": "success",
            "total": len(issues),
            "issues": [{
                "module_name": i.module_name,
                "error_type": i.error_type,
                "error_message": i.error_message,
                "severity": i.severity,
            } for i in issues]
        })
    except Exception as e:
        return jsonify({"status": "error", "error": str(e)}), 500


# ═══════════════════════════════════════════════════════════════════════════════
# SECTION 16: PERSISTENT KNOWLEDGE MEMORY ENDPOINTS
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/memory/store", methods=["POST"])
@validate_json("content")
def memory_store():
    """Store knowledge with automatic embedding."""
    memory = _get_persistent_memory()
    if memory is None:
        return jsonify({
            "status": "error",
            "error": "Persistent memory not initialized"
        }), 503
    
    data = request.get_json()
    try:
        entry = memory.store(
            content=data["content"],
            source=data.get("source", "api"),
            metadata=data.get("metadata"),
            tags=data.get("tags"),
        )
        return jsonify({
            "status": "success",
            "id": entry.id,
            "created_at": entry.created_at,
        })
    except Exception as e:
        logger.error(f"Memory store failed: {e}")
        return jsonify({"status": "error", "error": str(e)}), 500


@app.route("/memory/search")
def memory_search():
    """Search knowledge with semantic similarity."""
    memory = _get_persistent_memory()
    if memory is None:
        return jsonify({"status": "error", "error": "Persistent memory not initialized"}), 503
    
    query = request.args.get("q", "").strip()
    top_k = safe_int(request.args.get("top_k"), 5, 1, 100)
    
    if not query:
        return jsonify({"status": "error", "error": "q parameter required"}), 400
    
    try:
        results = memory.search(query, top_k=top_k)
        return jsonify({
            "status": "success",
            "query": query,
            "total": len(results),
            "results": [{
                "id": r.entry.id,
                "content": r.entry.content[:500] + "..." if len(r.entry.content) > 500 else r.entry.content,
                "source": r.entry.source,
                "score": round(r.score, 4),
                "created_at": r.entry.created_at,
            } for r in results]
        })
    except Exception as e:
        logger.error(f"Memory search failed: {e}")
        return jsonify({"status": "error", "error": str(e)}), 500


@app.route("/memory/status")
def memory_status():
    """Get persistent memory status."""
    memory = _get_persistent_memory()
    if memory is None:
        return jsonify({
            "status": "degraded",
            "error": "Persistent memory not available",
            "fallback": "In-memory only"
        })
    
    try:
        return jsonify({
            "status": "success",
            "entry_count": memory.entry_count,
            "has_embeddings": memory.has_embeddings,
            "backend_info": memory.backend_info,
        })
    except Exception as e:
        return jsonify({"status": "error", "error": str(e)}), 500


@app.route("/memory/get/<entry_id>")
def memory_get(entry_id: str):
    """Get a specific memory entry."""
    memory = _get_persistent_memory()
    if memory is None:
        return jsonify({"status": "error", "error": "Memory not initialized"}), 503
    
    try:
        entry = memory.get(entry_id)
        if entry is None:
            return jsonify({"status": "error", "error": "Entry not found"}), 404
        return jsonify({
            "status": "success",
            "entry": entry.to_dict()
        })
    except Exception as e:
        return jsonify({"status": "error", "error": str(e)}), 500


@app.route("/memory/delete/<entry_id>", methods=["DELETE"])
def memory_delete(entry_id: str):
    """Delete a memory entry."""
    memory = _get_persistent_memory()
    if memory is None:
        return jsonify({"status": "error", "error": "Memory not initialized"}), 503
    
    try:
        deleted = memory.delete(entry_id)
        return jsonify({
            "status": "success" if deleted else "not_found",
            "id": entry_id,
            "deleted": deleted
        })
    except Exception as e:
        return jsonify({"status": "error", "error": str(e)}), 500


@app.route("/memory/clear", methods=["POST"])
def memory_clear():
    """Clear all memory entries."""
    memory = _get_persistent_memory()
    if memory is None:
        return jsonify({"status": "error", "error": "Memory not initialized"}), 503
    
    try:
        memory.clear()
        return jsonify({"status": "success", "message": "All memory cleared"})
    except Exception as e:
        return jsonify({"status": "error", "error": str(e)}), 500


# ═══════════════════════════════════════════════════════════════════════════════
# SECTION 17: CIEC PIPELINE INTEGRATION ENDPOINTS
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/ciec/status")
def ciec_status():
    """Get overall CIEC pipeline status."""
    try:
        # Check each CIEC component
        components = {}
        
        # PLC Parser
        try:
            from sentinel.plc_parser import PLCSemanticParser
            parser = PLCSemanticParser()
            components["plc_parser"] = {"status": "ok"}
        except Exception as e:
            components["plc_parser"] = {"status": "error", "error": str(e)}
        
        # SCADA Observer
        try:
            from sentinel.scada_observer import SCADAObserver
            observer = SCADAObserver()
            components["scada_observer"] = {"status": "ok"}
        except Exception as e:
            components["scada_observer"] = {"status": "error", "error": str(e)}
        
        # Physics Twin
        try:
            from sentinel.physics_twin import PhysicsTwin
            twin = PhysicsTwin()
            components["physics_twin"] = {"status": "ok"}
        except Exception as e:
            components["physics_twin"] = {"status": "error", "error": str(e)}
        
        # Rule Engine
        try:
            from sentinel.rule_engine import RuleConstraintEngine
            engine = RuleConstraintEngine()
            components["rule_engine"] = {"status": "ok", "constraints": len(engine._constraints) if hasattr(engine, '_constraints') else 10}
        except Exception as e:
            components["rule_engine"] = {"status": "error", "error": str(e)}
        
        # Knowledge Graph
        try:
            from sentinel.knowledge_graph import KnowledgeGraph
            kg = KnowledgeGraph()
            components["knowledge_graph"] = {"status": "ok"}
        except Exception as e:
            components["knowledge_graph"] = {"status": "error", "error": str(e)}
        
        # Actor-Critic RL
        try:
            from sentinel.actor_critic import IndustrialActorCritic
            ac = IndustrialActorCritic(state_dim=32)
            components["actor_critic"] = {"status": "ok"}
        except Exception as e:
            components["actor_critic"] = {"status": "error", "error": str(e)}
        
        all_ok = all(c.get("status") == "ok" for c in components.values())
        
        return jsonify({
            "status": "success",
            "overall": "operational" if all_ok else "degraded",
            "components": components,
        })
        
    except Exception as e:
        return jsonify({"status": "error", "error": str(e)}), 500


@app.route("/ciec/pipeline-run", methods=["POST"])
def ciec_pipeline_run():
    """Execute a full CIEC pipeline cycle."""
    data = request.get_json() or {}
    results = {}
    
    try:
        # Step 1: Parse PLC (if source provided)
        if "plc_source" in data:
            from sentinel.plc_parser import PLCSemanticParser
            parser = PLCSemanticParser()
            results["plc_parse"] = parser.parse(data["plc_source"], data.get("program_name", "Main"))
        
        # Step 2: Validate constraints
        if "action" in data:
            from sentinel.rule_engine import RuleConstraintEngine
            engine = RuleConstraintEngine()
            results["constraint_validation"] = engine.validate(data.get("state", {}), data["action"]).__dict__
        
        # Step 3: Get RL action
        if data.get("get_action"):
            from sentinel.actor_critic import IndustrialActorCritic
            ac = IndustrialActorCritic(state_dim=32)
            state = data.get("state_vector", [0.1] * 32)
            action, info = ac.select_action(state)
            results["rl_action"] = action
            results["rl_info"] = info
        
        # Step 4: Evaluate in twin
        if "mutation_params" in data:
            from sentinel.physics_twin import PhysicsTwin
            twin = PhysicsTwin()
            promote, metrics = twin.evaluate_mutation(data["mutation_params"])
            results["twin_evaluation"] = {
                "promoted": promote,
                "metrics": metrics,
            }
        
        return jsonify({
            "status": "success",
            "results": results,
        })
        
    except Exception as e:
        logger.error(f"CIEC pipeline error: {e}")
        return jsonify({"status": "error", "error": str(e)}), 500


# ═══════════════════════════════════════════════════════════════════════════════
# SECTION 18: MAIN ENTRY POINT
# ═══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    # Run startup validation
    logger.info("╔════════════════════════════════════════════════════════════════╗")
    logger.info("║  KISWARM v4.9 — Sentinel API Server                           ║")
    logger.info("║  Enterprise AI Governance + Industrial Cognitive Platform      ║")
    logger.info("╠════════════════════════════════════════════════════════════════╣")
    
    # Validate paths
    path_validation = validate_paths()
    if not path_validation["valid"]:
        logger.warning("⚠ Path validation issues detected:")
        for name, info in path_validation["paths"].items():
            if not info["exists"]:
                logger.warning(f"  - {name}: {info['path']} does not exist")
    
    # Count endpoints
    endpoint_count = len([r for r in app.url_map.iter_rules() if r.endpoint != 'static'])
    
    logger.info(f"║  Endpoints registered: {endpoint_count:<42} ║")
    logger.info(f"║  Port: 11436                                                   ║")
    logger.info(f"║  KISWARM_HOME: {str(KISWARM_DIR):<46} ║")
    logger.info("╚════════════════════════════════════════════════════════════════╝")
    
    # Start the server
    app.run(host="127.0.0.1", port=11436, debug=False, threaded=True)
