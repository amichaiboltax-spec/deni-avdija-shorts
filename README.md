# אוטומציה יומית: Short על המשחקים של דני אבדיה ודני וולף

כל בוקר, לכל שחקן בנפרד: בודק אם הוא שיחק מאז אתמול. אם כן, נוצר סרטון משלו:
**מחקר** (בוקסקור מ-ESPN + חיפוש ציטוטים ותגובות עם Claude) → **תסריט** בסגנון viral-explainer-shorts
(Hook, "תבינו,", היפוך, השוואה ביתית, פאנץ' ו-CTA קצר) → **וידאו** (שחקן תלת־ממדי עם לכידת תנועה אמיתית שמטביע, קולע וחוסם,
קריינות של שדרן, קהל, קצב, כתוביות מסונכרנות, 1080x1920, ‎-14 LUFS) → **העלאה** לערוץ דרך YouTube Data API v3.

## מבנה
| קובץ | תפקיד |
|---|---|
| `check_deni_game.py` | נקודת הכניסה היומית: בודק משחק ומריץ הכל |
| `pipeline/players.py` | פרופיל לכל שחקן: שם, מספר, הגייה, מראה, האשטאגים. להוספת שחקן: פרופיל כאן ומפתח ב-matrix של ה-workflow |
| `state/` | אילו משחקים כבר קיבלו סרטון, קובץ לכל שחקן |
| `upload_youtube.py` | OAuth2 + העלאה (גם ידנית) |
| `pipeline/espn.py` | חיפוש המשחק, סטטיסטיקה מלאה, מהלכים |
| `pipeline/template_writer.py` | כותב התסריט החינמי (עברית, מספרים במילים, Hook, היפוך, השוואה) |
| `pipeline/polish.py`, `pipeline/gemini_client.py` | שיפור ניסוח חינמי עם Gemini, עם שומר עובדות |
| `pipeline/research.py` | איסוף העובדות (ESPN + סיכום המשחק; חיפוש ברשת רק עם Claude) |
| `pipeline/script_writer.py` | בוחר כותב: תבניות / Gemini / Claude, ובודק איכות |
| `pipeline/tts.py` | קריינות שדרן: Gemini TTS (חינם, עם המפתח) או edge-tts, עם זמן לכל מילה |
| `pipeline/sound.py`, `assets/sound/` | קהל, כדרור, רשת, חישוק, מוזיקה ומיקס (הכל מיוצר כאן, בלי רישיונות) |
| `pipeline/render.py` | ציר הזמן: כל סיומת נופלת על המילה שמכריזה עליה, ואז הילוך חוזר |
| `engine/` | מנוע התלת־ממד (three.js): שחקנים, מהלכים (`plays.js`), אולם, גרפיקת שידור |
| `tools/` | בנייה חד־פעמית של הדמויות, התנועות והקהל (לא רץ ביומיום) |
| `.github/workflows/daily-deni-short.yml` | הרצה אוטומטית כל בוקר (08:30 שעון ישראל בחורף) |
| `cron/` | חלופה: הרצה מהמחשב שלך עם cron |
| `docs/short_schema.md` | פורמט ה-JSON (אפשר להזין תסריט מוכן עם `--from-json`) |

כל ריצה שומרת ב-`output/<תאריך>_<game>/`: `research.json`, `short.json`, `short.md`, `short.mp4`, `thumbnail.jpg`, `timeline.json`.

## עלות: 0 ₪
- **כותב התסריט** בונה את הטקסט מנתוני ESPN ומהסיכום הרשמי של המשחק (AP/ESPN) לפי חוקי viral-explainer-shorts. חינם ובלי מפתח.
- **Gemini (חינם, אופציונלי):** עם `GEMINI_API_KEY` מ-[AI Studio](https://aistudio.google.com/apikey) הוא משפר רק את הניסוח והכותרת.
  שומר עובדות בודק כל סצנה: אם Gemini שינה מספר או שם, נשארת השורה המקורית. (בשכבה החינמית גוגל רשאית להשתמש בטקסט לשיפור המוצרים שלה, ונשלחים רק נתוני משחק ציבוריים.)
- **Claude API (בתשלום, לא חובה):** רק אם מגדירים `ANTHROPIC_API_KEY` (בלי מפתח Gemini), או `LLM_PROVIDER=claude`.
- קריינות (Gemini TTS / edge-tts), מנוע התלת־ממד, GitHub Actions ו-YouTube API: חינם.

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
1. להעלות את התיקייה לריפו ב-GitHub (ציבורי: דקות ההרצה חינם בלי הגבלה; פרטי: בערך 2,000 דקות בחודש, לא מספיק לשני שחקנים) (בלי `client_secrets.json` ו-`token.json` – הם ב-.gitignore).
2. Settings → Secrets and variables → Actions → **Secrets**:
   - `GEMINI_API_KEY` (חינם, מומלץ: הקול של השדרן מגיע ממנו)
   - `YOUTUBE_CLIENT_SECRETS_JSON` – כל התוכן של client_secrets.json
   - `YOUTUBE_TOKEN_JSON` – כל התוכן של token.json
3. ב-**Variables**: `YOUTUBE_PRIVACY` = `private` / `unlisted` / `public` (ברירת מחדל: public).
4. Actions → "Daily player Shorts" → **Run workflow** לבדיקה ראשונה (אפשר לבחור שחקן ; הסרטון נבנה וממתין לביקורת, ראו docs/review.md).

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
python check_deni_game.py --player wolf           # אותו דבר לדני וולף (ברירת המחדל: avdija)
python check_deni_game.py --no-upload             # לייצר בלי להעלות
python check_deni_game.py --game-id 401810123 --force
python check_deni_game.py --from-json samples/sample_short.json --no-upload   # רינדור מתסריט מוכן
python upload_youtube.py --video output/X/short.mp4 --meta output/X/short.json --privacy public
```

## חשוב לדעת
- **פרטיות ההעלאה**: פרויקט API שלא עבר ביקורת (audit) של YouTube – כל סרטון שמועלה דרכו ננעל כ-Private,
  גם אם ביקשת Public. כדי לפרסם אוטומטית לציבור צריך להגיש את הפרויקט ל-YouTube API audit (טופס של גוגל, חינם).
  עד אז: להיכנס ל-YouTube Studio ולהעביר ל-Public ידנית.
- **מכסה**: העלאה עולה 1,600 יחידות מתוך 10,000 ביום – מספיק גם לשני סרטונים ביום.
- **זכויות**: הפייפליין לא משתמש בצילומי משחק של ה-NBA (מוגן בזכויות יוצרים) – רק גרפיקה מקורית, סטטיסטיקה וקריינות.
  הדמויות מקוריות, בצבעי הקבוצות ובלי לוגואים.
- **מוזיקה**: הקצב נוצר בקוד. כדי להחליף אותו, לשים קובץ MP3 נטול תמלוגים ב-`assets/music/`.
- **זמן ריצה**: בערך שעה עד שעתיים לכל משחק ב-GitHub Actions (הציור על המעבד), פחות מדקה ביום בלי משחק.
- **קרדיטים**: three.js (MIT), דמויות על בסיס MakeHuman (CC0), גופן Heebo (OFL). The motion data used in this project was obtained
  from mocap.cs.cmu.edu. The database was created with funding from NSF EIA-0196217.
- **בדיקת עובדות**: המודל מקבל הוראה להשתמש רק בעובדות מהמחקר, אבל כדאי להעיף מבט ב-`short.md` לפני שמעבירים ל-Public.
- נתוני ESPN מגיעים מנקודות קצה ציבוריות לא רשמיות; אם המבנה ישתנה, הקוד ב-`pipeline/espn.py` הוא המקום לתקן.
