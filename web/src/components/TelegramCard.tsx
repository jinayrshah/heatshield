import { useEffect, useState } from 'react'
import { api } from '../api'
import { Card } from './ui'

/** Points people to the HeatShield Telegram bot. Hidden when the server has no bot. */
export function TelegramCard() {
  const [bot, setBot] = useState('')
  useEffect(() => {
    api.meta().then((m) => setBot(m.privacy.telegram_bot), () => undefined)
  }, [])
  if (!bot) return null
  return (
    <Card title="Get heat alerts on Telegram">
      <p>
        Chat with the HeatShield bot for a morning heat alert, peak-hour reminders and first aid, all inside
        Telegram. No app to install apart from Telegram, and no password.
      </p>
      <div className="btn-row">
        <a className="btn btn-primary" href={`https://t.me/${bot}`} target="_blank" rel="noreferrer">
          Open @{bot} in Telegram
        </a>
      </div>
      <p className="hint">
        Press <strong>Start</strong> in the chat and answer a few questions. Already signed up here? Use “Connect
        Telegram” in My alerts instead, so both share one account.
      </p>
    </Card>
  )
}
