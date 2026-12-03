from hashlib import sha256
import json


def finding(category, rule, path, language, line, end, evidence, explanation, impact,
            remediation, *, severity="medium", confidence="medium", detector=None,
            status="UNVERIFIED", identity=None):
    detector = detector or ("qualityguard" if category == "quality" else "secureguard")
    fingerprint = sha256(json.dumps([category, rule, path, line, end, identity]).encode()).hexdigest()
    return {
        "id": fingerprint, "category": category, "rule_id": rule, "severity": severity,
        "confidence": confidence, "language": language, "file": path, "start_line": line,
        "end_line": end, "evidence": evidence, "explanation": explanation, "impact": impact,
        "remediation": remediation, "detector": detector, "detector_version": "1",
        "verification_status": status,
    }
