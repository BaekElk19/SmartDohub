export function friendlyError(error: unknown, fallback = "操作没有完成") {
  const raw = error instanceof Error ? error.message : String(error || "")
  const normalized = raw.trim()

  if (!normalized) return `${fallback}，请稍后重试。`
  if (/failed to fetch|networkerror|load failed/i.test(normalized)) {
    return "无法连接本地服务，请确认 SmartDohub 仍在运行，然后重试。"
  }
  if (/timeout|timed out/i.test(normalized)) {
    return "操作超时，当前输入仍保留。请检查网络或模型服务后重试。"
  }
  if (/\b401\b|unauthorized|invalid api.?key/i.test(normalized)) {
    return "模型服务拒绝了请求，请检查当前模型的 API key。"
  }
  if (/\b403\b|forbidden/i.test(normalized)) {
    return "当前账号没有执行此操作的权限，请检查登录状态。"
  }
  if (/\b404\b|not found/i.test(normalized)) {
    return "所需内容不存在，可能已被移动或删除。请刷新页面后重试。"
  }
  if (/\b5\d\d\b|internal server error|traceback|typeerror/i.test(normalized)) {
    return `${fallback}，本地服务出现异常。请重试；若仍失败，可打开高级诊断查看详情。`
  }
  if (/^HTTP\s+\d+/i.test(normalized) || /<html|<!doctype/i.test(normalized)) {
    return `${fallback}，服务返回了无法识别的响应。请刷新页面后重试。`
  }

  if (/[一-鿿]/.test(normalized) && !/traceback|exception|[A-Z]:\\|\/api\//i.test(normalized)) {
    return normalized
  }
  return `${fallback}。请检查当前输入和服务状态后重试。`
}

export function messageTone(message: string): "success" | "warning" | "error" | "info" {
  if (/失败|错误|异常|无法|拒绝|不存在|未找到|未通过|过期|超时/i.test(message)) return "error"
  if (/请先|请检查|尚未|未配置|缺少|至少|最多|必须|等待/i.test(message)) return "warning"
  if (/已|成功|完成|正常|通过|保存|导入|刷新|找到/i.test(message)) return "success"
  return "info"
}
