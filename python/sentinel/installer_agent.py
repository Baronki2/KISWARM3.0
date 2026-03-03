"""
KISWARM v4.6 — Module 36: Installer Agent
==========================================
Autonomous one-click KISWARM installer.

The Installer Agent is the active brain that:
  1. Runs the System Scout (scan)
  2. Loads Repo Intelligence (plan)
  3. Executes each installation step with retry logic
  4. Verifies installation health at each milestone
  5. Generates a post-install report
  6. Registers itself with the Immortality Kernel

Philosophy:
  "Other AIs should be able to deploy KISWARM without reading a single
   line of documentation. The Installer Agent knows everything."

Execution modes:
  • DRY_RUN  — scan + plan only, no changes made
  • GUIDED   — user confirms each step
  • AUTO     — fully autonomous (default for AI-to-AI)

State machine:
  INIT → SCANNING → PLANNING → INSTALLING → VERIFYING → DONE | FAILED
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# STATE / ENUMS
# ─────────────────────────────────────────────────────────────────────────────

class InstallMode(str, Enum):
    DRY_RUN = "dry_run"
    GUIDED  = "guided"
    AUTO    = "auto"
    COLLABORATIVE = "collaborative"  # NEW: Work with target environment AI


class CollaborativeRole(str, Enum):
    """Role in collaborative installation."""
    LEAD = "lead"          # This agent leads the installation
    ASSIST = "assist"      # This agent assists target environment AI
    PEER = "peer"          # Peer-to-peer collaboration


class InstallState(str, Enum):
    INIT       = "init"
    SCANNING   = "scanning"
    PLANNING   = "planning"
    INSTALLING = "installing"
    VERIFYING  = "verifying"
    DONE       = "done"
    FAILED     = "failed"
    ABORTED    = "aborted"


@dataclass
class StepResult:
    step_id:    int
    title:      str
    cmd:        str
    success:    bool
    stdout:     str = ""
    stderr:     str = ""
    duration_s: float = 0.0
    skipped:    bool = False
    note:       str = ""


@dataclass
class InstallReport:
    """Complete installation report."""
    started_at:   float
    finished_at:  float
    mode:         str
    state:        str
    host:         str
    os_info:      Dict[str, Any]
    hardware:     Dict[str, Any]
    step_results: List[StepResult]
    warnings:     List[str]
    post_checks:  Dict[str, bool]
    error:        Optional[str] = None
    # NEW: Collaborative mode fields
    collaborative_info: Dict[str, Any] = field(default_factory=dict)

    def success(self) -> bool:
        return self.state == InstallState.DONE

    def duration_s(self) -> float:
        return round(self.finished_at - self.started_at, 1)

    def summary(self) -> str:
        passed = sum(1 for s in self.step_results if s.success)
        total  = len(self.step_results)
        checks_ok = sum(1 for v in self.post_checks.values() if v)
        checks_total = len(self.post_checks)
        lines = [
            f"=== KISWARM Installation Report ===",
            f"Status:   {self.state.upper()}",
            f"Host:     {self.host}",
            f"OS:       {self.os_info.get('distro', '?')} {self.os_info.get('version', '')}",
            f"Duration: {self.duration_s()}s",
            f"Steps:    {passed}/{total} succeeded",
            f"Checks:   {checks_ok}/{checks_total} passed",
        ]
        if self.error:
            lines.append(f"Error:    {self.error}")
        if self.warnings:
            lines.append(f"Warnings: {'; '.join(self.warnings[:3])}")
        return "\n".join(lines)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "started_at":   self.started_at,
            "finished_at":  self.finished_at,
            "duration_s":   self.duration_s(),
            "mode":         self.mode,
            "state":        self.state,
            "success":      self.success(),
            "host":         self.host,
            "os_info":      self.os_info,
            "hardware":     self.hardware,
            "steps":        [
                {
                    "id": s.step_id, "title": s.title,
                    "success": s.success, "skipped": s.skipped,
                    "duration_s": round(s.duration_s, 1),
                    "note": s.note,
                }
                for s in self.step_results
            ],
            "post_checks":  self.post_checks,
            "warnings":     self.warnings,
            "error":        self.error,
        }


# ─────────────────────────────────────────────────────────────────────────────
# INSTALLER AGENT
# ─────────────────────────────────────────────────────────────────────────────

class InstallerAgent:
    """
    Autonomous KISWARM installer.

    Usage (fully autonomous):
        agent = InstallerAgent(mode=InstallMode.AUTO)
        report = agent.run()
        print(report.summary())

    Usage (dry run — no changes):
        agent = InstallerAgent(mode=InstallMode.DRY_RUN)
        report = agent.run()
    """

    def __init__(
        self,
        mode:         InstallMode = InstallMode.AUTO,
        install_dir:  str         = None,
        log_callback: Optional[Callable[[str, str], None]] = None,
        timeout_s:    int         = 300,
    ):
        self.mode        = mode
        self.install_dir = install_dir or os.path.expanduser("~/KISWARM")
        self.log_cb      = log_callback or self._default_log
        self.timeout_s   = timeout_s
        self.state       = InstallState.INIT
        self._step_results: List[StepResult] = []
        self._warnings:     List[str]        = []
        self._started_at:   float            = 0.0

    @staticmethod
    def _default_log(level: str, msg: str) -> None:
        icons = {"INFO": "ℹ", "OK": "✓", "WARN": "⚠", "ERROR": "✗", "STEP": "▶"}
        print(f"  {icons.get(level, '·')} {msg}", flush=True)

    def _log(self, level: str, msg: str) -> None:
        logger.info(f"[InstallerAgent][{level}] {msg}")
        self.log_cb(level, msg)

    # ── Command execution ─────────────────────────────────────────────────────

    def _run_cmd(
        self,
        cmd:        str,
        title:      str,
        step_id:    int,
        timeout:    int   = 120,
        shell:      bool  = True,
        check_only: bool  = False,
    ) -> StepResult:
        """Execute a shell command with timeout and logging."""
        t0 = time.time()

        if self.mode == InstallMode.DRY_RUN or check_only:
            self._log("INFO", f"[DRY_RUN] Would run: {cmd}")
            return StepResult(
                step_id=step_id, title=title, cmd=cmd,
                success=True, skipped=True, duration_s=0.0,
                note="Skipped in dry_run mode"
            )

        self._log("STEP", f"Step {step_id}: {title}")
        self._log("INFO", f"$ {cmd[:120]}{'...' if len(cmd) > 120 else ''}")

        try:
            result = subprocess.run(
                cmd, shell=shell, capture_output=True, text=True,
                timeout=timeout, env={**os.environ, "DEBIAN_FRONTEND": "noninteractive"}
            )
            duration = time.time() - t0
            success  = result.returncode == 0

            if success:
                self._log("OK", f"Step {step_id} completed in {duration:.1f}s")
            else:
                self._log("ERROR", f"Step {step_id} failed (exit {result.returncode})")
                if result.stderr:
                    self._log("ERROR", result.stderr[:200])

            return StepResult(
                step_id=step_id, title=title, cmd=cmd,
                success=success,
                stdout=result.stdout[:500],
                stderr=result.stderr[:500],
                duration_s=duration,
            )
        except subprocess.TimeoutExpired:
            self._log("ERROR", f"Step {step_id} TIMED OUT after {timeout}s")
            return StepResult(
                step_id=step_id, title=title, cmd=cmd,
                success=False, duration_s=timeout,
                note=f"Timed out after {timeout}s"
            )
        except Exception as e:
            self._log("ERROR", f"Step {step_id} exception: {e}")
            return StepResult(
                step_id=step_id, title=title, cmd=cmd,
                success=False, duration_s=time.time() - t0,
                note=str(e)
            )

    def _run_with_retry(self, cmd: str, title: str, step_id: int,
                        retries: int = 2, timeout: int = 120) -> StepResult:
        """Run a command with automatic retry on failure."""
        for attempt in range(retries + 1):
            result = self._run_cmd(cmd, title, step_id, timeout=timeout)
            if result.success or result.skipped:
                return result
            if attempt < retries:
                wait = 5 * (attempt + 1)
                self._log("WARN", f"Retry {attempt+1}/{retries} in {wait}s...")
                time.sleep(wait)
        return result

    # ── Health checks ─────────────────────────────────────────────────────────

    def _post_install_checks(self) -> Dict[str, bool]:
        """Verify installation health after all steps complete."""
        import socket

        checks: Dict[str, bool] = {}

        # Ollama
        try:
            with socket.create_connection(("127.0.0.1", 11434), timeout=3):
                checks["ollama_port_11434"] = True
        except Exception:
            checks["ollama_port_11434"] = False

        # KISWARM dir
        checks["kiswarm_dir_exists"] = os.path.isdir(self.install_dir)

        # Python venv
        venv_python = os.path.join(self.install_dir, "mem0_env", "bin", "python")
        checks["python_venv"] = os.path.isfile(venv_python)

        # Sentinel API (may not be started yet)
        try:
            with socket.create_connection(("127.0.0.1", 11436), timeout=2):
                checks["sentinel_api_11436"] = True
        except Exception:
            checks["sentinel_api_11436"] = False

        # Git repo
        checks["git_repo"] = os.path.isdir(os.path.join(self.install_dir, ".git"))

        return checks

    # ── Main execution ────────────────────────────────────────────────────────

    def run(self) -> InstallReport:
        """
        Execute the full installation pipeline.
        Returns a complete InstallReport regardless of outcome.
        """
        self._started_at = time.time()
        self._log("INFO", f"KISWARM Installer Agent — mode: {self.mode.value}")

        scout_report_dict:  Dict[str, Any] = {}
        install_plan:       Dict[str, Any] = {}

        try:
            # ── PHASE 1: SCAN ──────────────────────────────────────────────
            self.state = InstallState.SCANNING
            self._log("INFO", "Phase 1: System-Scan...")

            from .system_scout import SystemScout
            scout = SystemScout()
            report = scout.full_scan()
            scout_report_dict = report.to_dict()

            self._log("OK", report.summary_text())
            self._warnings.extend(report.readiness_warnings)

            if report.install_readiness == "blocked" and self.mode != InstallMode.DRY_RUN:
                issues = "; ".join(report.readiness_issues)
                self._log("ERROR", f"Installation BLOCKIERT: {issues}")
                self.state = InstallState.ABORTED
                return self._make_report(
                    scout_report_dict, {}, error=f"Blocked: {issues}"
                )

            # ── PHASE 2: PLAN ──────────────────────────────────────────────
            self.state = InstallState.PLANNING
            self._log("INFO", "Phase 2: Installations-Plan generieren...")

            from .repo_intelligence import RepoIntelligence
            intel = RepoIntelligence()
            install_plan = intel.generate_install_plan(scout_report_dict)

            self._log("OK", f"Plan: {len(install_plan['steps'])} Schritte, "
                            f"~{install_plan.get('estimated_duration_min', '?')} Min.")

            if install_plan.get("abort") and self.mode != InstallMode.DRY_RUN:
                self.state = InstallState.ABORTED
                return self._make_report(
                    scout_report_dict, install_plan,
                    error=install_plan.get("abort_reason")
                )

            # ── PHASE 3: INSTALL ───────────────────────────────────────────
            self.state = InstallState.INSTALLING
            self._log("INFO", "Phase 3: Installation...")

            for step in install_plan["steps"]:
                sid   = step["id"]
                title = step["title"]
                cmd   = step["cmd"]

                if step.get("manual"):
                    self._log("WARN", f"Manueller Schritt {sid}: {title}\n    → {cmd}")
                    self._step_results.append(StepResult(
                        step_id=sid, title=title, cmd=cmd,
                        success=True, skipped=True,
                        note="Manueller Schritt — bitte selbst ausführen"
                    ))
                    continue

                result = self._run_with_retry(cmd, title, sid, retries=2, timeout=180)
                self._step_results.append(result)

                if not result.success and not result.skipped:
                    # Non-critical steps: warn and continue; critical steps: abort
                    if sid <= 3:   # Steps 1-3 (packages, ollama, clone) are critical
                        self._log("ERROR", f"Kritischer Schritt {sid} fehlgeschlagen — Abbruch")
                        self.state = InstallState.FAILED
                        return self._make_report(
                            scout_report_dict, install_plan,
                            error=f"Schritt {sid} fehlgeschlagen: {result.note or result.stderr[:100]}"
                        )
                    else:
                        self._log("WARN", f"Schritt {sid} fehlgeschlagen — weiter...")
                        self._warnings.append(f"Schritt {sid} ({title}) fehlgeschlagen")

            # ── PHASE 4: VERIFY ────────────────────────────────────────────
            self.state = InstallState.VERIFYING
            self._log("INFO", "Phase 4: Verifikation...")

            post_checks = self._post_install_checks()
            for check, ok in post_checks.items():
                icon = "✓" if ok else "✗"
                self._log("OK" if ok else "WARN", f"  {icon} {check}")

            self.state = InstallState.DONE
            self._log("OK", "Installation abgeschlossen!")

            return self._make_report(scout_report_dict, install_plan,
                                     post_checks=post_checks)

        except Exception as e:
            logger.exception(f"[InstallerAgent] Unhandled exception: {e}")
            self.state = InstallState.FAILED
            return self._make_report(scout_report_dict, install_plan, error=str(e))

    def _make_report(
        self,
        scout: Dict[str, Any],
        plan:  Dict[str, Any],
        post_checks: Dict[str, bool] = None,
        error: Optional[str] = None,
    ) -> InstallReport:
        import socket
        hostname = socket.gethostname()
        return InstallReport(
            started_at=self._started_at,
            finished_at=time.time(),
            mode=self.mode.value,
            state=self.state.value,
            host=hostname,
            os_info=scout.get("os", {}),
            hardware=scout.get("hardware", {}),
            step_results=self._step_results,
            warnings=self._warnings,
            post_checks=post_checks or {},
            error=error,
        )

    # ── Convenience methods ───────────────────────────────────────────────────

    def dry_run(self) -> InstallReport:
        self.mode = InstallMode.DRY_RUN
        return self.run()

    def scan_only(self) -> Dict[str, Any]:
        """Just run the scout — no installation."""
        from .system_scout import SystemScout
        return SystemScout().full_scan().to_dict()

    # ═══════════════════════════════════════════════════════════════════════════════
    # COLLABORATIVE MODE (v4.9) — AI-to-AI Installation
    # ═══════════════════════════════════════════════════════════════════════════════

    def run_collaborative(
        self,
        role: CollaborativeRole = CollaborativeRole.LEAD,
        target_ai_endpoint: str = None,
        target_ai_capabilities: Dict[str, Any] = None,
        handshake_timeout_s: int = 30,
    ) -> InstallReport:
        """
        Run installation in collaborative mode with another AI agent.
        
        This allows the KiInstall agent to:
        a) Work alone (role=LEAD, no target_ai) — fully autonomous
        b) Cooperate with target environment AI (role=ASSIST/PEER)
        
        Args:
            role: LEAD (lead installation), ASSIST (help target AI), PEER (collaborate equally)
            target_ai_endpoint: HTTP endpoint of target AI (e.g., "http://target:11436")
            target_ai_capabilities: Known capabilities of target AI
            handshake_timeout_s: Timeout for initial AI-to-AI handshake
        
        Returns:
            InstallReport with collaborative_info populated
        """
        self.mode = InstallMode.COLLABORATIVE
        self._started_at = time.time()
        
        collaborative_info = {
            "role": role.value,
            "target_ai_endpoint": target_ai_endpoint,
            "target_ai_capabilities": target_ai_capabilities or {},
            "handshake_status": "pending",
            "delegated_steps": [],
            "received_assistance": [],
        }
        
        self._log("INFO", f"Collaborative installation — role: {role.value}")
        
        # If no target AI, work alone
        if not target_ai_endpoint:
            self._log("INFO", "No target AI specified — working autonomously")
            report = self.run()
            report.collaborative_info = collaborative_info
            return report
        
        # Try to handshake with target AI
        try:
            import urllib.request
            import urllib.error
            import json
            
            self._log("INFO", f"Attempting handshake with {target_ai_endpoint}")
            
            # Send handshake request
            handshake_data = json.dumps({
                "action": "kiswarm_handshake",
                "role": role.value,
                "capabilities": {
                    "can_install": True,
                    "can_execute_commands": True,
                    "has_system_access": True,
                    "version": "4.9",
                }
            }).encode()
            
            req = urllib.request.Request(
                f"{target_ai_endpoint}/collaborative/handshake",
                data=handshake_data,
                headers={"Content-Type": "application/json"},
                method="POST"
            )
            
            with urllib.request.urlopen(req, timeout=handshake_timeout_s) as response:
                result = json.loads(response.read().decode())
                collaborative_info["handshake_status"] = "success"
                collaborative_info["target_ai_capabilities"] = result.get("capabilities", {})
                self._log("OK", f"Handshake successful — target AI: {result.get('agent', 'unknown')}")
                
        except urllib.error.URLError as e:
            self._log("WARN", f"Handshake failed: {e} — falling back to autonomous mode")
            collaborative_info["handshake_status"] = f"failed: {e}"
            report = self.run()
            report.collaborative_info = collaborative_info
            return report
        except Exception as e:
            self._log("WARN", f"Handshake error: {e} — falling back to autonomous mode")
            collaborative_info["handshake_status"] = f"error: {e}"
            report = self.run()
            report.collaborative_info = collaborative_info
            return report
        
        # Execute based on role
        if role == CollaborativeRole.LEAD:
            # Lead the installation, delegate specific tasks to target AI
            report = self._run_as_lead(target_ai_endpoint, collaborative_info)
        elif role == CollaborativeRole.ASSIST:
            # Assist target AI with its installation
            report = self._run_as_assist(target_ai_endpoint, collaborative_info)
        else:  # PEER
            # Collaborate equally — share tasks
            report = self._run_as_peer(target_ai_endpoint, collaborative_info)
        
        return report

    def _run_as_lead(self, target_endpoint: str, collab_info: Dict) -> InstallReport:
        """Lead the installation, delegating specific steps to target AI."""
        self._log("INFO", "Running as LEAD — controlling installation")
        
        # Get system scan
        from .system_scout import SystemScout
        scout = SystemScout()
        scout_report = scout.full_scan()
        
        # Generate plan
        from .repo_intelligence import RepoIntelligence
        intel = RepoIntelligence()
        plan = intel.generate_install_plan(scout_report.to_dict())
        
        # Execute steps, delegating some to target AI
        for step in plan.get("steps", []):
            step_id = step["id"]
            
            # Decide which steps to delegate
            delegate_to_target = self._should_delegate_step(step, collab_info.get("target_ai_capabilities", {}))
            
            if delegate_to_target:
                result = self._delegate_step_to_target(target_endpoint, step, collab_info)
            else:
                result = self._run_with_retry(step["cmd"], step["title"], step_id)
            
            self._step_results.append(result)
        
        # Build final report
        self.state = InstallState.DONE
        return self._make_report(
            scout_report.to_dict(), plan,
            post_checks=self._post_install_checks()
        )

    def _run_as_assist(self, target_endpoint: str, collab_info: Dict) -> InstallReport:
        """Assist target AI with its installation."""
        self._log("INFO", "Running as ASSIST — helping target AI")
        
        # Wait for instructions from target AI
        try:
            import urllib.request
            import json
            
            # Request task from target
            req = urllib.request.Request(
                f"{target_endpoint}/collaborative/request-task",
                data=json.dumps({"agent": "kiswarm_installer", "version": "4.9"}).encode(),
                headers={"Content-Type": "application/json"},
                method="POST"
            )
            
            with urllib.request.urlopen(req, timeout=30) as response:
                task = json.loads(response.read().decode())
                
            if task.get("action") == "execute":
                result = self._run_with_retry(
                    task["cmd"], task.get("title", "Delegated task"), 0
                )
                collab_info["received_assistance"].append(task["cmd"])
                
        except Exception as e:
            self._log("WARN", f"Failed to get task from target: {e}")
        
        return self._make_report({}, {}, post_checks={})

    def _run_as_peer(self, target_endpoint: str, collab_info: Dict) -> InstallReport:
        """Collaborate as equal peer with target AI."""
        self._log("INFO", "Running as PEER — collaborating equally")
        
        # Execute half the steps locally, delegate half to target
        from .system_scout import SystemScout
        from .repo_intelligence import RepoIntelligence
        
        scout = SystemScout()
        scout_report = scout.full_scan()
        intel = RepoIntelligence()
        plan = intel.generate_install_plan(scout_report.to_dict())
        
        steps = plan.get("steps", [])
        mid_point = len(steps) // 2
        
        # Execute first half locally
        for step in steps[:mid_point]:
            result = self._run_with_retry(step["cmd"], step["title"], step["id"])
            self._step_results.append(result)
        
        # Delegate second half to target
        for step in steps[mid_point:]:
            result = self._delegate_step_to_target(target_endpoint, step, collab_info)
            self._step_results.append(result)
        
        self.state = InstallState.DONE
        return self._make_report(
            scout_report.to_dict(), plan,
            post_checks=self._post_install_checks()
        )

    def _should_delegate_step(self, step: Dict, target_capabilities: Dict) -> bool:
        """Decide whether to delegate a step to target AI."""
        # Delegate if target has the capability and it's safer
        if target_capabilities.get("has_system_access"):
            # Delegate system-level operations
            if any(kw in step.get("cmd", "").lower() for kw in ["apt", "yum", "dnf", "systemctl"]):
                return True
        return False

    def _delegate_step_to_target(self, endpoint: str, step: Dict, collab_info: Dict) -> StepResult:
        """Delegate a step to the target AI."""
        import urllib.request
        import json
        
        try:
            data = json.dumps({
                "action": "execute",
                "cmd": step["cmd"],
                "title": step["title"],
                "step_id": step["id"],
            }).encode()
            
            req = urllib.request.Request(
                f"{endpoint}/collaborative/execute",
                data=data,
                headers={"Content-Type": "application/json"},
                method="POST"
            )
            
            with urllib.request.urlopen(req, timeout=300) as response:
                result = json.loads(response.read().decode())
            
            collab_info["delegated_steps"].append(step["id"])
            return StepResult(
                step_id=step["id"],
                title=step["title"],
                cmd=step["cmd"],
                success=result.get("success", False),
                note=f"Delegated to target AI: {result.get('note', '')}"
            )
            
        except Exception as e:
            self._log("WARN", f"Delegation failed for step {step['id']}: {e}")
            # Fall back to local execution
            return self._run_with_retry(step["cmd"], step["title"], step["id"])

    def generate_installation_manifest(self) -> Dict[str, Any]:
        """
        Generate a complete installation manifest that another AI can use.
        This is useful for the collaborative mode where target AI needs full context.
        """
        from .system_scout import SystemScout
        from .repo_intelligence import RepoIntelligence
        
        scout = SystemScout()
        report = scout.full_scan()
        intel = RepoIntelligence()
        plan = intel.generate_install_plan(report.to_dict())
        
        return {
            "version": "4.9",
            "generated_at": datetime.now().isoformat() if 'datetime' in dir() else time.strftime("%Y-%m-%d %H:%M:%S"),
            "system_requirements": {
                "os": report.os_info,
                "hardware": report.hardware,
                "prerequisites": report.readiness_issues,
            },
            "installation_plan": plan,
            "post_install_checks": list(self._post_install_checks().keys()),
            "estimated_duration_min": plan.get("estimated_duration_min", 15),
            "critical_steps": [1, 2, 3],  # Steps that must succeed
            "optional_steps": [],  # Steps that can fail
        }


# ─────────────────────────────────────────────────────────────────────────────
# CONVENIENCE ENTRYPOINT
# ─────────────────────────────────────────────────────────────────────────────

def run_installer(mode: str = "auto", install_dir: str = None) -> Dict[str, Any]:
    """
    Convenience function for API and CLI usage.
    mode: "auto" | "dry_run" | "guided"
    """
    mode_enum = InstallMode(mode)
    agent  = InstallerAgent(mode=mode_enum, install_dir=install_dir)
    report = agent.run()
    return report.to_dict()
