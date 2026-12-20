**Refine** settings

The friendlier way to change these is **Tools ▸ Refine ▸ Settings…**. Edit this JSON only if you prefer to. Invalid values are ignored and replaced by the default.

- `enabled` (true/false): master switch. When false, Anki looks exactly as it does without Refine.
- `accent`: highlight colour. One of `jade` (default), `blue`, `indigo`, `violet`, `rose`, `amber`, `teal`, `graphite`, or any colour as `"#RRGGBB"` (Refine adjusts it per theme if text on it would be hard to read).
- `density`: `comfortable` (default) or `compact`.
- `contrast`: `standard` (default) or `high` (black and white backgrounds, stronger borders, all text at WCAG AAA 7:1).
- `font`: interface font. `""` (default: Refine's Hanken Grotesk), `"system"`, or the name of an installed font, e.g. `"Atkinson Hyperlegible"`.
- `surfaces`: turn individual screens on or off (all default to true):
  - `toolbar`: the top toolbar (Decks, Add, Browse, Stats, Sync).
  - `deck_browser`: the deck list / home screen.
  - `overview`: the screen shown after you click a deck.
  - `reviewer`: the review screen and its answer bar.
  - `qt_chrome`: menus, scrollbars and other native widgets.
  - `pages`: Statistics, Deck Options and the "finished this deck" screen use Refine's colours and fonts.
  - `sidebar`: left sidebar and header on Home, Overview and Stats, with Statistics shown inside the main window. Off brings back the classic top toolbar and the Stats window.
- `reviewer.ease_colors` (true/false, default true): colour the Again / Hard / Good / Easy buttons.
- `home`: panels on the home screen (all default to true):
  - `hero`: the "cards waiting" headline with the Study button.
  - `today`: cards studied and time spent today.
  - `activity`: 26-week activity heatmap with your streak.
  - `forecast`: cards due over the next 7 days.
- `motion`: `smooth` (default: gentle fades between screens and on hover) or `reduced`. Your system's reduced-motion setting always turns motion off.
- `deck_click`: `select` (default: a click on a deck name selects it and stays on Home; double-click opens the overview) or `overview` (Anki's usual behaviour).
- `daily_goal` (number, default 0): cards per day shown as progress in the Today panel. 0 means no goal.
- `cards`: optional card-content polish, all off by default. Your note type's styling still wins:
  - `japanese`: Japanese font for text your note type marks as Japanese (`lang="ja"`) and tidier furigana.
  - `furigana_hover`: hide furigana until you hover it or reveal the answer (needs `japanese`).
  - `controls`: tidier type-in answer box and comparison, and audio replay buttons that follow the light/dark card background.
  - `typography`: line spacing, a comfortable line length, and Chinese/Korean fonts for text marked with `lang`.
- `schema_version`: internal; do not edit.

Your own CSS goes in `user_files/user.css` in this add-on's folder (Settings ▸ Custom CSS… creates it). It loads after Refine's styles on every screen Refine styles, never on card content, and is kept when Refine updates.

If a screen misbehaves, set its entry under `surfaces` to false. Refine also does this by itself if a screen raises an error.
