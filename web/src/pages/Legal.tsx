import type { Meta } from '../api'
import { Card } from '../components/ui'

// Plain-language notice written for India's Digital Personal Data Protection Act, 2023.
// If you change this text, change POLICY_VERSION in backend/accounts.py too.

function Contact({ meta }: { meta: Meta | null }) {
  const email = meta?.privacy.contact_email
  const bot = meta?.privacy.telegram_bot
  if (!email && !bot) return <>through the contact details on the About page.</>
  return (
    <>
      {email && <>by email to <a href={`mailto:${email}`}>{email}</a></>}
      {email && bot && ' or '}
      {bot && <>by message to <a href={`https://t.me/${bot}`} target="_blank" rel="noreferrer">@{bot}</a> on Telegram</>}
      .
    </>
  )
}

export function PrivacyPage({ meta }: { meta: Meta | null }) {
  return (
    <div className="page prose">
      <div className="page-head">
        <h1>Privacy notice</h1>
        <p className="lede">Version {meta?.privacy.policy_version ?? '…'}. HeatShield is a free student project from Mumbai.</p>
      </div>
      <Card title="What we store">
        <ul>
          <li><strong>Your area</strong>, rounded to about 1 km. Never your exact location.</li>
          <li><strong>Your work</strong>: type of work, working hours, and whether you are new to the heat.</li>
          <li><strong>Your name</strong>, only if you type one.</li>
          <li><strong>Your Telegram chat or WhatsApp number</strong>, only if you connect one.</li>
          <li><strong>The alerts we sent you</strong> and whether they arrived.</li>
          <li>When you agreed to this notice, and which version.</li>
        </ul>
        <p>We do not store passwords, exact locations, contacts or anything from your phone.</p>
      </Card>
      <Card title="Why">
        <p>Only to send you heat alerts for your area and work, and to count (without names) how many alerts were sent and arrived. We never sell or share your data, and we show no ads.</p>
      </Card>
      <Card title="How long">
        <ul>
          <li>Alerts are deleted after 90 days.</li>
          <li>If you do not use HeatShield for a year, we send one warning. If you still do not use it in the next 30 days, we delete your account.</li>
          <li>Nightly backups of the database are kept for 14 days, then deleted.</li>
        </ul>
      </Card>
      <Card title="Your rights">
        <ul>
          <li><strong>See and change</strong> your details any time on the My alerts page, or with /settings in the bot.</li>
          <li><strong>Delete everything</strong> with "Delete my data" on the My alerts page, or /stop in the bot. It is deleted at once; backups go within 14 days.</li>
          <li><strong>Withdraw consent</strong> the same way: deleting your account stops all processing.</li>
          <li><strong>Questions or complaints</strong>: contact us <Contact meta={meta} /> If you are not satisfied, you can complain to the Data Protection Board of India.</li>
        </ul>
      </Card>
      <Card title="Where it is kept">
        <p>On one server we rent from Microsoft Azure (Malaysia West region). Weather comes from Open-Meteo, and maps from OpenFreeMap and OpenStreetMap: when you open the map, your browser asks them for map tiles. Telegram or Meta (WhatsApp) carry the messages if you connect them.</p>
      </Card>
    </div>
  )
}

export function TermsPage() {
  return (
    <div className="page prose">
      <div className="page-head">
        <h1>Terms of use</h1>
      </div>
      <Card title="Guidance, not medical advice">
        <p>HeatShield gives heat-risk guidance from weather forecasts. Forecasts can be wrong, and your body, clothes and work site can make the heat worse than shown. If someone feels unwell, stop work, cool them down, and call <a href="tel:108">108</a>. Always follow your doctor and your site's safety rules.</p>
      </Card>
      <Card title="Free, with no promise">
        <p>HeatShield is a free student project. We try to send every alert on time, but cannot promise it. Do not rely on it as your only warning.</p>
      </Card>
      <Card title="Fair use">
        <p>Do not try to break, overload or copy the service. We limit how many requests one connection can make.</p>
      </Card>
      <Card title="Changes">
        <p>If we change these terms or the <a href="#/privacy">privacy notice</a>, we will show the new version here.</p>
      </Card>
    </div>
  )
}
