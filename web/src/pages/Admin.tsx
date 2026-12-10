import { useState } from 'react'
import { api, type AdminSummary } from '../api'
import { Card } from '../components/ui'

// Operator page. Shows counts only, never personal data. The token is kept
// for this browser tab only (sessionStorage), never in the address bar.
const KEY = 'hs.admin'

export function AdminPage() {
  const [token, setToken] = useState(() => sessionStorage.getItem(KEY) ?? '')
  const [data, setData] = useState<AdminSummary | null>(null)
  const [error, setError] = useState('')

  const load = async (e?: React.FormEvent) => {
    e?.preventDefault()
    setError('')
    try {
      setData(await api.adminSummary(token))
      sessionStorage.setItem(KEY, token)
    } catch (err) {
      setData(null)
      sessionStorage.removeItem(KEY)
      setError((err as Error).message)
    }
  }

  return (
    <div className="page">
      <div className="page-head"><h1>Operator</h1></div>
      <Card title="Sign in">
        <form className="inline-form" onSubmit={load}>
          <label className="field-label" htmlFor="admin-token">Admin token</label>
          <input id="admin-token" type="password" autoComplete="off" value={token} onChange={(e) => setToken(e.target.value)} />
          <button className="btn btn-primary">Open</button>
        </form>
        {error && <p className="form-error" role="alert">{error}</p>}
      </Card>
      {data && (
        <>
          <Card title="Forecasts">
            <p>{data.forecast_cells.cached} cells cached, {data.forecast_cells.stale} stale{data.stale_wards.length > 0 && ` (wards: ${data.stale_wards.join(', ')})`}.</p>
          </Card>
          <Card title="Deliveries by channel">
            <div className="table-wrap">
              <table>
                <thead><tr><th scope="col">Channel</th><th scope="col">Sent</th><th scope="col">Failed</th></tr></thead>
                <tbody>
                  {Object.entries(data.deliveries).map(([ch, d]) => (
                    <tr key={ch}><td>{ch}</td><td>{d.sent}</td><td>{d.failed}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
          <Card title="Users by ward">
            <div className="table-wrap">
              <table>
                <thead><tr><th scope="col">Ward</th><th scope="col">Users</th></tr></thead>
                <tbody>
                  {Object.entries(data.users_by_ward).map(([w, n]) => <tr key={w}><td>{w}</td><td>{n}</td></tr>)}
                </tbody>
              </table>
            </div>
          </Card>
          <Card title="Recent job runs">
            <div className="table-wrap">
              <table>
                <thead><tr><th scope="col">Job</th><th scope="col">Started (UTC)</th><th scope="col">Result</th><th scope="col">Detail</th></tr></thead>
                <tbody>
                  {data.job_runs.map((r, i) => (
                    <tr key={i}>
                      <td>{r.job}</td>
                      <td>{r.started_at.slice(0, 16).replace('T', ' ')}</td>
                      <td>{r.ok ? '✓ ok' : '✗ failed'}</td>
                      <td>{r.detail}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </>
      )}
    </div>
  )
}
