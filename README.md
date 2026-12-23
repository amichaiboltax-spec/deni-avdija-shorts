# אוטומציה יומית: Short על המשחק של דני אבדיה

כל בוקר: בודק אם דני אבדיה שיחק ב-24 השעות האחרונות. אם כן:
**מחקר** (בוקסקור מ-ESPN + חיפוש ציטוטים ותגובות עם Claude) → **תסריט** בסגנון viral-explainer-shorts
(Hook, "תבינו,", היפוך, השוואה ביתית, פאנץ' ו-CTA קצר) → **נכסי וידאו** (קריינות עברית, דמות מצוירת,
כתוביות מסונכרנות, 1080x1920, ‎-14 LUFS) → **העלאה** לערוץ דרך YouTube Data API v3.

## מבנה
| קובץ | תפקיד |
|---|---|
| `check_deni_game.py` | נקודת הכניסה היומית: בודק משחק ומריץ הכל |
| `upload_youtube.py` | OAuth2 + העלאה (גם ידנית) |
| `pipeline/espn.py` | חיפוש המשחק, סטטיסטיקה מלאה, מהלכים |
| `pipeline/template_writer.py` | כותב התסריט החינמי (עברית, מספרים במילים, Hook, היפוך, השוואה) |
| `pipeline/polish.py`, `pipeline/gemini_client.py` | שיפור ניסוח חינמי עם Gemini, עם שומר עובדות |
| `pipeline/research.py` | איסוף העובדות (ESPN + סיכום המשחק; חיפוש ברשת רק עם Claude) |
| `pipeline/script_writer.py` | בוחר כותב: תבניות / Gemini / Claude, ובודק איכות |
| `pipeline/render.py`, `pipeline/tts.py` | קריינות, גרפיקה, כתוביות, רינדור MP4 |
| `.github/workflows/daily-deni-short.yml` | הרצה אוטומטית כל בוקר (08:30 שעון ישראל בחורף) |
| `cron/` | חלופה: הרצה מהמחשב שלך עם cron |
| `docs/short_schema.md` | פורמט ה-JSON (אפשר להזין תסריט מוכן עם `--from-json`) |

כל ריצה שומרת ב-`output/<תאריך>_<game>/`: `research.json`, `short.json`, `short.md`, `short.mp4`, `thumbnail.jpg`, קבצי קריינות.

## עלות: 0 ₪
- **כותב התסריט** בונה את הטקסט מנתוני ESPN ומהסיכום הרשמי של המשחק (AP/ESPN) לפי חוקי viral-explainer-shorts. חינם ובלי מפתח.
- **Gemini (חינם, אופציונלי):** עם `GEMINI_API_KEY` מ-[AI Studio](https://aistudio.google.com/apikey) הוא משפר רק את הניסוח והכותרת.
  שומר עובדות בודק כל סצנה: אם Gemini שינה מספר או שם, נשארת השורה המקורית. (בשכבה החינמית גוגל רשאית להשתמש בטקסט לשיפור המוצרים שלה, ונשלחים רק נתוני משחק ציבוריים.)
- **Claude API (בתשלום, לא חובה):** רק אם מגדירים `ANTHROPIC_API_KEY` (בלי מפתח Gemini), או `LLM_PROVIDER=claude`.
- קריינות (edge-tts), גרפיקה, GitHub Actions ו-YouTube API: חינם.

## מה צריך לספק (פעם אחת)
1. **(אופציונלי) מפתח Gemini חינמי** – `GEMINI_API_KEY`.
2. **פרויקט ב-Google Cloud** (חינם, בלי כרטיס אשראי):
   - להפעיל את **YouTube Data API v3**.
   - OAuth consent screen: סוג External, להוסיף את עצמך כ-Test user, ואז **Publish app** (מצב Production).
     במצב Testing גוגל מבטלת את ה-refresh token אחרי 7 ימים והאוטומציה תיפול.
   - Credentials → Create OAuth client ID → **Desktop app** → להוריד כ-`client_secrets.json` לתיקיית הפרויקט.
3. **התחברות חד-פעמית** במחשב שלך:
   ```bash
   python -m venv .venv && .venv/bin/pip install -r requirements.txt   # + ffmpeg מותקן
   .venv/bin/python upload_youtube.py --auth      # נפתח דפדפן, בוחרים את הערוץ, נוצר token.json
   ```

## הפעלה ב-GitHub Actions (מומלץ)
1. להעלות את התיקייה לריפו **פרטי** ב-GitHub (בלי `client_secrets.json` ו-`token.json` – הם ב-.gitignore).
2. Settings → Secrets and variables → Actions → **Secrets**:
   - `GEMINI_API_KEY` (אופציונלי, חינם)
   - `YOUTUBE_CLIENT_SECRETS_JSON` – כל התוכן של client_secrets.json
   - `YOUTUBE_TOKEN_JSON` – כל התוכן של token.json
3. ב-**Variables**: `YOUTUBE_PRIVACY` = `private` / `unlisted` / `public` (ברירת מחדל: private).
4. Actions → "Daily Deni Avdija Short" → **Run workflow** לבדיקה ראשונה (אפשר לסמן no_upload).

## הפעלה מקומית עם cron
```bash
cp .env.example .env   # אופציונלי: GEMINI_API_KEY
crontab -e             # להדביק את השורה מ-cron/crontab.example
```

## הפעלה מקומית ב-Windows (Task Scheduler)
```bat
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env      &rem אופציונלי: GEMINI_API_KEY
schtasks /Create /SC DAILY /ST 08:30 /TN "DeniShorts" /TR "\"%CD%\cron\run_daily_windows.bat\""
```
צריך ffmpeg מותקן ב-PATH (למשל `winget install Gyan.FFmpeg`). המחשב צריך להיות דלוק בשעה הזו.

## פקודות שימושיות
```bash
python check_deni_game.py --check-only            # רק לבדוק אם שיחק
python check_deni_game.py --no-upload             # לייצר בלי להעלות
python check_deni_game.py --game-id 401810123 --force
python check_deni_game.py --from-json samples/sample_short.json --no-upload   # רינדור מתסריט מוכן
python upload_youtube.py --video output/X/short.mp4 --meta output/X/short.json --privacy public
```

## חשוב לדעת
- **פרטיות ההעלאה**: פרויקט API שלא עבר ביקורת (audit) של YouTube – כל סרטון שמועלה דרכו ננעל כ-Private,
  גם אם ביקשת Public. כדי לפרסם אוטומטית לציבור צריך להגיש את הפרויקט ל-YouTube API audit (טופס של גוגל, חינם).
  עד אז: להיכנס ל-YouTube Studio ולהעביר ל-Public ידנית.
- **מכסה**: העלאה עולה 1,600 יחידות מתוך 10,000 ביום – מספיק לסרטון יומי.
- **זכויות**: הפייפליין לא משתמש בצילומי משחק של ה-NBA (מוגן בזכויות יוצרים) – רק גרפיקה מקורית, סטטיסטיקה וקריינות.
  אפשר להוסיף תמונות רקע משלך דרך `image_path` בכל סצנה.
- **מוזיקה**: לשים קובץ MP3 נטול תמלוגים ב-`assets/music/` והוא יתווסף בעוצמה נמוכה.
- **בדיקת עובדות**: המודל מקבל הוראה להשתמש רק בעובדות מהמחקר, אבל כדאי להעיף מבט ב-`short.md` לפני שמעבירים ל-Public.
- נתוני ESPN מגיעים מנקודות קצה ציבוריות לא רשמיות; אם המבנה ישתנה, הקוד ב-`pipeline/espn.py` הוא המקום לתקן.
