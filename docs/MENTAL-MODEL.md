# MENTAL-MODEL — Price Pulse in plain English

Read this to stay in control of the system without reading the code.

**What it is:** a robot that visits product pages for you on a timer, writes down the price each time, and pings your phone when the price is at or below the number you chose.

**The parts, as a shop-watching crew**
- **Adapter** = a specialist who knows how one particular shop lays out its page. Daraz specialist, Amazon specialist, and so on. A new shop means hiring a new specialist, and nobody else changes.
- **Scraper manager** = the dispatcher who looks at the link and sends the right specialist.
- **Database** = the notebook. It lists the products you watch, every price ever seen, and every alert sent. It survives restarts.
- **Price engine** = the accountant. It compares today's price with yesterday's, your target, and the all-time low and high.
- **Notifier** = the messenger who texts your phone via ntfy and remembers what they already told you, so they don't repeat themselves.
- **Scheduler** = the alarm clock that wakes the crew up every few hours.
- **Dashboard** = the window where you see the notebook and add or remove products.

**Three rules that keep it honest**
1. If the specialist can't read the price, that is "unknown", not zero. Unknown never triggers an alert.
2. Only compare prices in the same currency.
3. One alert per price drop, not one per check.

**If something breaks, ask:** Did the shop change its page (adapter/fixture)? Did it block us (403/429, slow down)? Did the check run (scheduler log)? Was a price saved (history table)? Was the alert attempted (notifications table)?
