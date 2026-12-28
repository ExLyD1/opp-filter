# Admin guide

Admin ids live in `ADMIN_IDS`. Non-admins get no reply from `/admin` or `adm:` callbacks. The admin panel is Ukrainian.

## Open the panel

Send `/admin` or `/stats`.

```
📊 Статистика     👥 Користувачі
🎁 Видати доступ  🚫 Забрати доступ
🗑 Видалити       🩺 Стан системи
💬 Зворотний зв'язок
```

## Grant free access

1. `/admin` → Видати доступ.
2. Send `@username` or a numeric id. Several entries can share one message. Cancel is on the prompt.
3. Or `/grant @name optional note`.
4. If the friend has not opened the bot yet, the grant waits. On their `/start` they become `free`, skip trial and paywall, and you get "@name joined with free access".
5. Free users never see a paywall.

## Revoke

`/admin` → Забрати доступ, or `/revoke @name`. The user falls back to an unexpired paid period, then an unexpired trial, otherwise `expired`. Profile and channels stay.

## Users

Users lists 10 per page as `@username · статус · остання активність`. Filters: Усі / Пробні / Безкоштовні / Платні / Пауза / Закінчився / Без онбордингу. Open a row for the card: id, username, plain-language status, language, time zone, tags, channels, cards, 👍/👎/applied, last digest. Card buttons: Дати безкоштовний доступ, Видалити (with confirmation), Назад.

## Delete

Delete asks for Підтвердити. Profile, channels, matches, check-ins, forms, feedback messages, and events are removed. Payments stay for accounting (`user_id` cleared). Active grants are revoked. The confirm text says they can start a new trial; pause instead if you want to block them. Users who blocked the bot are skipped by digests until they unblock.

## Stats

Stats shows, for день / тиждень / місяць / усе: new users, onboarded, trials, free, paid, expired, paused, digests, cards, feedback, AI spend total and per entitled user, channel health. Dates are Europe/Kyiv, for example `26 груд 2026, 20:16`, plus a relative form. If the last collection is older than 24 hours, the screen adds ⚠️ and «Збір давно не запускався». The funnel block is:

`старт → профіль надіслано → онбординг завершено → перший дайджест → кінець пробного періоду → оплата`

with counts and step conversion %. Completed trial means `trial_ended` while still onboarded. Converted means first payment during the trial or within 7 days after it ended.

## Feedback

`/admin` → Зворотний зв'язок lists the latest 10 messages with category, user, and date. Each forwarded note has «↩️ Відповісти». The reply is sent to the user as «💬 Відповідь розробника:». Users can send at most 5 notes a day, 2000 characters each. A subscription is not required.

## Health and alerts

Стан системи shows monitor connection, last collect/extract/digest, today's spend vs budget, and failed channels. If collection is paused after a session error, the screen says so and shows the reason.

You are notified when:

- a user says they do not need the bot
- a user goes silent and is paused
- a user blocks the bot
- a first payment arrives
- a user sends feedback
- the daily AI budget trips (once per day)
- the monitor, backlog, or failed-channel thresholds fire
- a job fails 3 ticks in a row (the alert includes the error class, a short cleaned message, and the consecutive count)
- the monitoring session dies or was used from two places (collection pauses; follow the Ukrainian fix steps in the message)

## Pause vs delete

Paused users receive no digests and cost no ranker calls. Resume is on the pause message and in Сповіщення. Prefer pause when you may want them back.
