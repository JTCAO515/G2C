package cn.go2china.android.hk.me

// Verbatim reviewed en/zh copy from CJLioUser. The location in this build is Me → Privacy.
internal fun privacyNotice(kind: ConsentKind,language: String): String = when (kind) {
    ConsentKind.MEMORY -> if (language == "zh") """开启后，Lio 会根据对话提出可以记住的偏好与事实（为此，对话内容会发给 AI 模型）。这些建议会随你的账号保存在服务器上；你点「记住」后才成为记忆，用于以后的对话。你可以随时查看、修改和删除记忆，或在「我的」→「隐私」里关闭。请不要让它记住健康、证件、宗教等敏感信息，或可识别他人的信息。""" else """Once on, Lio suggests preferences and facts it could remember from your chats (the chat content goes to the AI model for this). These suggestions are stored on our servers with your account; they become memories used in later chats only when you tap Remember. You can view, edit and delete memories at any time, or turn this off under Me → Privacy. Please do not let it remember health, ID or religious information, or information that identifies other people."""
    ConsentKind.REVIEW -> if (language == "zh") """做什么：只有你同意后，我们才会读取你的对话，而且只从你同意之后的对话中不定期抽取一小部分（你发的文字和 Lio 的回答，不含你保存的记忆），先在我们位于中国香港的服务器上由程序去标识。

目的和方式：去标识后传到我们工作人员在中国大陆的工作电脑上，由他们阅读，或者用 AI 模型 Claude 分析（从中国大陆提供给位于美国的 Anthropic, PBC），找出 Lio 答错或没帮上的地方。我们不用它训练 AI 模型。

我们使用的是 Anthropic 面向个人用户的服务。Anthropic 按其自己的条款和隐私政策处理这些内容，不是受我们委托（为提供和维护服务、安全与防滥用审查、遵守法律等），保存期限由它确定；我们已关闭「用这些内容改进 Anthropic 模型」的选项。联系方式：privacy@anthropic.com；隐私政策：www.anthropic.com/legal/privacy，你也可以通过这些方式向 Anthropic 行使权利。发给 Anthropic 的内容不带你的账号，所以 Anthropic 可能无法按你的身份找出。

对你的主要影响：去标识只能处理常见格式，人名、地址、行踪、换了说法的健康信息等可能留在文字里。这些信息不是改进服务所必需的，但一旦发出，可能由 Anthropic 按其条款保存。

我们这边的副本读完即删，最长保存 30 天。

不同意的，我们不读取你的对话，App 其他功能都不受影响。你可以随时在「我的」→「隐私」里撤回，也可以发邮件到 hello@go2china.space 撤回（请注明你的账号，例如邀请码）；撤回不影响撤回前已经进行的处理。""" else """What: only if you agree, and only from chats after you agree, we take a small sample of your Lio chats from time to time (what you sent and Lio’s replies, not your saved memories). A program de-identifies it on our servers in Hong Kong first.

Why and how: it goes to our staff’s work computers in mainland China, where they read it or analyse it with the AI model Claude, provided from mainland China to Anthropic, PBC in the United States, to find where Lio got things wrong or didn’t help. We do not use it to train AI models.

We use Anthropic’s service for individual users. Anthropic handles these conversations under its own terms and privacy policy, not on our instructions (to provide and maintain its service, for safety and misuse review, to comply with law), and keeps them for a period it sets; we have turned off the setting that lets Anthropic use them to improve its models. Contact: privacy@anthropic.com; privacy policy: www.anthropic.com/legal/privacy, also where you exercise your rights with Anthropic. What we send carries no account, so Anthropic may be unable to find it by who you are.

Main effect on you: de-identification only catches common formats. Names, addresses, where you went, or health information put in other words can stay in the text. They are not needed to improve the service, but once sent, Anthropic may keep them under its terms.

Our copy is deleted once read, and kept no longer than 30 days.

If you don’t agree, we do not read your chats, and nothing else in the app changes. You can withdraw at any time under Me → Privacy, or by emailing hello@go2china.space with your account (for example your invite code); withdrawing does not affect processing that already took place."""
}
