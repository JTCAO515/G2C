import { login } from '../actions';

export default async function Login({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const { error } = await searchParams;
  const configured = !!process.env.LAB_PASSWORD;
  return (
    <main className="login-shell">
      <div className="card login-card">
        <h1>Lio Lab</h1>
        {!configured ? (
          <p className="notice" style={{ marginBottom: 0 }}>还没有设置 LAB_PASSWORD。在 Vercel 项目的环境变量里设置后重新部署。</p>
        ) : (
          <form action={login} className="grid">
            <label className="field">
              密码
              <input
                type="password"
                name="password"
                autoComplete="current-password"
                enterKeyHint="go"
                autoFocus
                required
              />
            </label>
            {error && <span className="small" style={{ color: 'var(--bad)' }}>密码不对</span>}
            <button className="primary" type="submit">进入</button>
          </form>
        )}
      </div>
    </main>
  );
}
