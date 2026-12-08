(() => {
  const workbench = "https://jtadmin.go2china.space";
  const page = document.getElementById("beta-page");
  const status = document.getElementById("beta-page-status");
  const accountView = new URL("/admin/beta-users/fragment", workbench);
  const state = new URLSearchParams(window.location.search).get("state");
  if (["unbound", "bound", "retired"].includes(state)) accountView.searchParams.set("state", state);

  async function showUsers() {
    try {
      const response = await fetch(accountView, {
        cache: "no-store",
        credentials: "include",
        redirect: "error",
      });
      if (!response.ok) {
        status.textContent = ({
          401: "请用管理员账号登录 JT 工作台，再回到这里刷新。",
          403: "当前工作台账号没有外测用户管理权限。",
          404: "香港工作台尚未开放此外测管理入口。",
        })[response.status] ?? "香港工作台暂不可用，请稍后刷新。";
        return;
      }
      const view = new DOMParser().parseFromString(await response.text(), "text/html");
      page.replaceChildren(...view.body.childNodes);
    } catch {
      status.textContent = "暂时无法连接香港工作台。请检查入口是否已启用，或稍后刷新。";
    } finally {
      page.setAttribute("aria-busy", "false");
    }
  }

  showUsers();
})();
