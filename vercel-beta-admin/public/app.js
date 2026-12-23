(() => {
  const workbench = "https://jtadmin.go2china.space";
  const targetPage = `${workbench}/admin/beta-users`;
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
          401: `请先登录 JT 工作台，或直接访问 ${targetPage} 查看外测与账号池。`,
          403: "当前工作台账号没有该只读外壳访问权限（仅限管理员，日常运营请前往 jtadmin.go2china.space）。",
          404: `此外壳读取入口已关闭。请前往唯一运营台 ${targetPage}。`,
        })[response.status] ?? `香港工作台暂不可用，请稍后刷新或直接访问 ${targetPage}。`;
        return;
      }
      const view = new DOMParser().parseFromString(await response.text(), "text/html");
      page.replaceChildren(...view.body.childNodes);
    } catch {
      status.textContent = `暂时无法连接香港工作台。请检查入口是否已启用，或直接访问 ${targetPage}。`;
    } finally {
      page.setAttribute("aria-busy", "false");
    }
  }

  showUsers();
})();
