import re
from dataclasses import dataclass

from app.core.enums import FindingSeverity, PolicyAction, SecurityDecision


POLICY_VERSION = "security-policy-v1"


@dataclass(frozen=True)
class StaticSource:
    path: str
    source_url: str
    content: str | None


@dataclass(frozen=True)
class StaticFinding:
    code: str
    severity: FindingSeverity
    action: PolicyAction
    title: str
    detail: str
    source_path: str
    source_url: str
    line_number: int
    evidence_excerpt: str | None


@dataclass(frozen=True)
class SecurityAssessment:
    decision: SecurityDecision
    safety_score: int
    requires_approval: bool
    conclusion: str
    findings: list[StaticFinding]


@dataclass(frozen=True)
class _Rule:
    code: str
    severity: FindingSeverity
    action: PolicyAction
    title: str
    detail: str
    pattern: re.Pattern[str]


# 这些规则只是可追踪的静态信号，不是“代码安全证明”。
# Phase 5 仍必须经过 Cost Check 和最小权限 Sandbox Policy，才能考虑 L2。
_RULES = (
    _Rule(
        "PRIVILEGED_CONTAINER",
        FindingSeverity.CRITICAL,
        PolicyAction.BLOCK,
        "请求特权容器",
        "发现 privileged Docker 配置；V0.1 明确禁止自动执行。",
        re.compile(r"(?:--privileged\b|\bprivileged\s*:\s*true\b)", re.I),
    ),
    _Rule(
        "DOCKER_SOCKET_ACCESS",
        FindingSeverity.CRITICAL,
        PolicyAction.BLOCK,
        "访问 Docker Socket",
        "发现 Docker Socket 路径；它可能控制宿主 Docker，V0.1 直接阻止。",
        re.compile(r"/var/run/docker\.sock", re.I),
    ),
    _Rule(
        "HOST_NAMESPACE",
        FindingSeverity.HIGH,
        PolicyAction.BLOCK,
        "共享宿主命名空间",
        "发现 host network/pid/ipc 配置；不符合最小隔离原则。",
        re.compile(r"\b(?:network_mode|pid|ipc)\s*:\s*[\"']?host\b", re.I),
    ),
    _Rule(
        "ROOT_HOST_MOUNT",
        FindingSeverity.CRITICAL,
        PolicyAction.BLOCK,
        "可能挂载宿主根目录",
        "发现根目录挂载形式；V0.1 不允许把宿主敏感目录交给陌生代码。",
        re.compile(r"^\s*-?\s*[\"']?/:/(?:[^\s\"']+)", re.I),
    ),
    _Rule(
        "DESTRUCTIVE_ROOT_COMMAND",
        FindingSeverity.CRITICAL,
        PolicyAction.BLOCK,
        "发现破坏性根目录命令",
        "发现针对根目录的递归删除信号，禁止自动执行。",
        re.compile(r"\brm\s+-[a-z]*r[a-z]*f[a-z]*\s+/(?:\s|$)", re.I),
    ),
    _Rule(
        "ELEVATED_PRIVILEGE",
        FindingSeverity.HIGH,
        PolicyAction.APPROVAL_REQUIRED,
        "要求提升系统权限",
        "文档或脚本出现 sudo；后续运行必须人工判断，不能自动授予。",
        re.compile(r"(?:^|\s)sudo(?:\s|$)", re.I),
    ),
    _Rule(
        "PIPE_TO_SHELL",
        FindingSeverity.HIGH,
        PolicyAction.APPROVAL_REQUIRED,
        "远程内容直接交给 Shell",
        "发现 curl/wget 管道执行形式；必须人工检查来源和内容。",
        re.compile(r"\b(?:curl|wget)\b[^\n|]{0,300}\|\s*(?:ba)?sh\b", re.I),
    ),
    _Rule(
        "SENSITIVE_HOME_ACCESS",
        FindingSeverity.HIGH,
        PolicyAction.APPROVAL_REQUIRED,
        "请求访问敏感用户文件",
        "发现 SSH、浏览器 Cookie 或用户凭据路径；默认不向沙箱提供。",
        re.compile(r"(?:~/\.ssh|/\.ssh/|id_rsa|id_ed25519|Cookies\.sqlite|Login Data)", re.I),
    ),
    _Rule(
        "PRIVATE_CREDENTIAL_REQUIRED",
        FindingSeverity.HIGH,
        PolicyAction.APPROVAL_REQUIRED,
        "可能需要私人 Token 或 API Key",
        "发现凭据环境变量名；即使服务免费，也必须人工批准是否提供。",
        re.compile(
            r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)*_(?:API_KEY|KEY|TOKEN|SECRET)\b",
        ),
    ),
    _Rule(
        "REAL_DATABASE_ACCESS",
        FindingSeverity.HIGH,
        PolicyAction.APPROVAL_REQUIRED,
        "可能连接真实数据库",
        "发现数据库连接配置；后续只能使用隔离测试数据，真实数据库必须批准。",
        re.compile(r"\bDATABASE_URL\b|\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?)://", re.I),
    ),
    _Rule(
        "GPU_REQUIREMENT",
        FindingSeverity.MEDIUM,
        PolicyAction.APPROVAL_REQUIRED,
        "可能需要 GPU",
        "发现 CUDA/NVIDIA/GPU 运行信号；GPU 自动预算为 0，必须人工批准。",
        re.compile(r"\b(?:CUDA|NVIDIA|--gpus?|nvidia-container-runtime)\b", re.I),
    ),
    _Rule(
        "BROAD_SYSTEM_CAPABILITY",
        FindingSeverity.HIGH,
        PolicyAction.APPROVAL_REQUIRED,
        "请求异常系统能力",
        "发现设备映射或 SYS_ADMIN 等高权限能力；默认不自动授予。",
        re.compile(r"\bSYS_ADMIN\b|\bcap_add\s*:|^\s*devices\s*:", re.I),
    ),
    _Rule(
        "PRODUCTION_CONFIGURATION",
        FindingSeverity.HIGH,
        PolicyAction.APPROVAL_REQUIRED,
        "出现生产环境配置",
        "发现明确的 production 环境设置；测试不得连接或改变生产环境。",
        re.compile(r"\b(?:NODE_ENV|APP_ENV|ENVIRONMENT)\s*[:=]\s*[\"']?production\b", re.I),
    ),
)


def _redact_excerpt(line: str) -> str:
    compact = " ".join(line.strip().split())[:240]
    # 静态证据只需证明“出现了凭据要求”，不能把可能的真实值复制进数据库。
    compact = re.sub(
        r"((?:KEY|TOKEN|SECRET|PASSWORD|DATABASE_URL)\s*[:=]\s*)[^\s,;]+",
        r"\1<redacted>",
        compact,
        flags=re.I,
    )
    compact = re.sub(
        r"([a-z][a-z0-9+.-]*://)[^/\s:@]+:[^@\s/]+@",
        r"\1<redacted>:<redacted>@",
        compact,
        flags=re.I,
    )
    return compact


def redact_evidence_text(text: str) -> str:
    """运行日志与静态证据使用同一套凭据脱敏规则。"""
    return "\n".join(_redact_excerpt(line) for line in text.splitlines())


def _sensitive_path_finding(source: StaticSource) -> StaticFinding | None:
    normalized = source.path.lower()
    basename = normalized.rsplit("/", 1)[-1]
    if basename in {".env", ".env.production", "id_rsa", "id_ed25519"} or normalized.endswith(
        (".pem", ".p12", ".pfx", ".key")
    ):
        return StaticFinding(
            code="SENSITIVE_FILE_TRACKED",
            severity=FindingSeverity.HIGH,
            action=PolicyAction.APPROVAL_REQUIRED,
            title="仓库包含可能敏感的文件路径",
            detail="仅凭路径不能确认内容是否为真实凭据；在人工确认前不向自动测试放行。",
            source_path=source.path,
            source_url=source.source_url,
            line_number=0,
            evidence_excerpt=None,
        )
    return None


def assess_security(
    sources: list[StaticSource],
    *,
    tree_truncated: bool,
    inspected_file_count: int,
) -> SecurityAssessment:
    findings: list[StaticFinding] = []
    seen: set[tuple[str, str, int]] = set()
    for source in sources:
        path_finding = _sensitive_path_finding(source)
        if path_finding is not None:
            key = (path_finding.code, path_finding.source_path, path_finding.line_number)
            if key not in seen:
                findings.append(path_finding)
                seen.add(key)
        if source.content is None:
            continue
        for line_number, line in enumerate(source.content.splitlines(), start=1):
            for rule in _RULES:
                if not rule.pattern.search(line):
                    continue
                key = (rule.code, source.path, line_number)
                if key in seen:
                    continue
                findings.append(
                    StaticFinding(
                        code=rule.code,
                        severity=rule.severity,
                        action=rule.action,
                        title=rule.title,
                        detail=rule.detail,
                        source_path=source.path,
                        source_url=source.source_url,
                        line_number=line_number,
                        evidence_excerpt=_redact_excerpt(line),
                    )
                )
                seen.add(key)

    severity_penalty = {
        FindingSeverity.CRITICAL: 35,
        FindingSeverity.HIGH: 20,
        FindingSeverity.MEDIUM: 10,
        FindingSeverity.LOW: 3,
        FindingSeverity.INFO: 0,
    }
    # 同一种信号重复很多次不应把分数机械压到 0；安全结论仍保留全部逐行证据，
    # 分数只按“风险类型”扣分，避免大型仓库因重复文档行被误导性惩罚。
    penalty_by_code: dict[str, int] = {}
    for item in findings:
        penalty_by_code[item.code] = max(
            penalty_by_code.get(item.code, 0), severity_penalty[item.severity]
        )
    safety_score = max(0, 100 - sum(penalty_by_code.values()))
    if any(item.action == PolicyAction.BLOCK for item in findings):
        decision = SecurityDecision.BLOCKED
        conclusion = "静态核验发现禁止项；不得进入自动运行。"
    elif any(item.action == PolicyAction.APPROVAL_REQUIRED for item in findings):
        decision = SecurityDecision.APPROVAL_REQUIRED
        conclusion = "静态核验发现敏感能力；只有人工批准后才可继续评估。"
    elif tree_truncated or inspected_file_count == 0:
        decision = SecurityDecision.INSUFFICIENT_EVIDENCE
        conclusion = "仓库结构或关键文本读取不完整，证据不足，不能自动放行。"
    else:
        decision = SecurityDecision.ELIGIBLE_FOR_L2
        conclusion = "未命中当前静态禁止项，可进入 Phase 5 的成本与沙箱评估；这不等于代码安全。"

    return SecurityAssessment(
        decision=decision,
        safety_score=safety_score,
        requires_approval=decision == SecurityDecision.APPROVAL_REQUIRED,
        conclusion=conclusion,
        findings=findings,
    )
