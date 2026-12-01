import { useEffect, useState } from 'react'
import { api, type StationStatus } from '../api'
import { Card } from '../components/ui'

function age(min: number): string {
  if (min < 90) return `${min} min ago`
  if (min < 48 * 60) return `${Math.round(min / 60)} h ago`
  return `${Math.round(min / 1440)} days ago`
}

function Stations() {
  const [stations, setStations] = useState<StationStatus[] | null>(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    api.stations().then((r) => setStations(r.stations)).catch(() => setFailed(true))
  }, [])
  if (failed) return <p className="hint">The station list could not be loaded.</p>
  if (stations === null) return <p className="hint">Loading stations…</p>
  if (stations.length === 0) return <p className="hint">No station readings collected yet.</p>
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr><th>Station</th><th>Ward</th><th>Last reading</th><th>Air</th><th>Humidity</th><th>Wind</th></tr>
        </thead>
        <tbody>
          {stations.map((s) => (
            <tr key={s.id}>
              <td>{s.name}</td>
              <td>{s.ward || '–'}</td>
              <td>{s.last ? age(s.last.age_min) : 'none yet'}{s.last && s.last.flags.length > 0 ? ' (flagged)' : ''}</td>
              <td>{s.last?.air_c != null ? `${s.last.air_c.toFixed(1)} °C` : '–'}</td>
              <td>{s.last?.rh_pct != null ? `${Math.round(s.last.rh_pct)} %` : '–'}</td>
              <td>{s.last?.wind_ms != null ? `${s.last.wind_ms.toFixed(1)} m/s` : '–'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function AboutPage() {
  return (
    <div className="page prose">
      <div className="page-head">
        <h1>About HeatShield</h1>
        <p className="lede">Heat-stress warnings for people who work outdoors, starting in Mumbai and working for any location.</p>
      </div>
      <Card title="Why not just the temperature?">
        <p>
          Mumbai's heat is dangerous because of humidity as much as temperature. When the air is humid, sweat cannot cool the body. HeatShield uses
          <strong> Wet Bulb Globe Temperature (WBGT)</strong>, the measure used to set safe work limits around the world. It combines temperature, humidity, sun and wind.
        </p>
      </Card>
      <Card title="How the numbers are made">
        <ol>
          <li>Hourly weather forecast from Open-Meteo (temperature, humidity, wind, sunshine, pressure).</li>
          <li>WBGT for each hour with the Liljegren (2008) physics model, checked against Liljegren's own code and ECMWF's thermofeel to within 0.02 °C.</li>
          <li>The safe limit for your type of work from NIOSH (2016) and ISO 7243, with stricter limits for people new to the heat.</li>
          <li>Minutes of work and rest per hour so your average effort stays under the limit, rounded down to be safe.</li>
        </ol>
        <p>
          Risk levels: <strong>Safe</strong> is more than 2° under the limit, <strong>Caution</strong> is within 2°, <strong>High</strong> is over the limit but some work is allowed each hour, and <strong>Extreme</strong> means stop that work.
        </p>
      </Card>
      <Card title="Mumbai coverage">
        <p>
          Alerts and the map cover all 24 BMC wards. Six focus wards with contrasting conditions are used for checking accuracy: M/E (Govandi, Mankhurd), L (Kurla), G/N (Dharavi, Dadar), K/E (Andheri East), A (Colaba) and P/S (Goregaon, Aarey).
        </p>
        <p>The weather model has a grid of about 10 km, so neighbouring wards can show the same values today. A street-level model trained on satellite data is coming next.</p>
      </Card>
      <Card title="Weather stations we check against">
        <p>
          To measure how good the forecast is, HeatShield stores readings from real weather stations every hour and compares them with what was
          forecast. Readings are kept as received; doubtful ones are flagged, never deleted.
        </p>
        <Stations />
      </Card>
      <Card title="Privacy">
        <p>
          Your location is rounded to about 1 km before it is stored. Your account lives on your device with no password or phone number required. You can pause or delete everything at any time from My alerts.
        </p>
      </Card>
      <Card title="For developers">
        <p>
          The open API is documented at <a href="/api/docs">/api/docs</a>.
        </p>
      </Card>
    </div>
  )
}
