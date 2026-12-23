package cn.go2china.android.hk.auth

internal fun authNotice(result: AuthResult, language: String, setup: Boolean = false): String? {
    fun t(en: String, zh: String) = language.copyFor(en, zh)
    return when (result) {
        AuthResult.INPUT -> t("Check your email, password or code.", "请检查邮箱、密码或验证码格式。")
        AuthResult.DENIED -> t("Sign-in failed. Check your details or request a new code.", "登录失败。请检查输入或重新获取验证码。")
        AuthResult.INVITE_DENIED -> t("Invitation unavailable.", "邀请码不可用。")
        AuthResult.CLOSED -> t("Registration is currently closed.", "暂未开放注册。")
        AuthResult.UNAVAILABLE -> t("Couldn’t check sign-in methods. Check your connection and try again.", "暂时无法获取登录方式，请检查网络后重试。")
        AuthResult.OFF -> t("Email sign-in is currently unavailable.", "邮箱登录暂未开放。")
        AuthResult.THROTTLED -> t("Too many attempts. Please wait.", "尝试次数过多，请稍后再试。")
        AuthResult.UNKNOWN -> if (setup) t("We couldn’t confirm the change. Try signing in with the new password.",
            "密码修改结果未确认，请尝试用新密码登录。")
            else t("We couldn’t confirm the result. Nothing was resent.", "结果未确认，未自动重发。")
        AuthResult.EXPIRED -> t("Session or code expired. Start again.", "登录或验证码已失效，请重新开始。")
        AuthResult.LENGTH -> t("Use 8–128 characters without control characters.", "请使用 8 至 128 个字符，不能包含控制字符。")
        AuthResult.COMMON -> t("Choose a less common password.", "请换一个不常用的密码。")
        AuthResult.EMAIL -> t("Your password must differ from your email.", "密码不能与邮箱相同。")
        AuthResult.TOO_EARLY -> t("Renew in the final 24 hours.", "可在到期前 24 小时内续期。")
        AuthResult.UNCHANGED -> t("The expiry hasn’t been extended.", "服务器未延长会话，请查看到期时间。")
        AuthResult.RENEWED -> t("Session renewed.", "已续期。")
        AuthResult.BUSY -> t("An earlier request is still pending.", "上一项请求仍在处理中。")
        else -> null
    }
}
