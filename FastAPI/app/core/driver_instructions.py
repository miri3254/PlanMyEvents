"""Driver (out / return) instructions — caterer email "הוראות למוביל" (1.11), user 2026-11-30.

Two kinds of content:
- Event details the driver needs (boxes, contacts, access, dishware, drop-off) are EVENT FIELDS.
- General instructions are RICH TEXT blocks below. Settings hold the caterer-edited default
  (table document_texts, event_id NULL); an event may keep its own edited copy (event_id set).
The return sheet's fixed item rows stay a simple editable list (lookup driver_return_fixed).
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.waiter_instructions import SUMMARY_QUESTIONS

# key -> (title, default HTML). Order = order on the driver sheets and in the event form.
DRIVER_TEXT_SECTIONS: dict[str, tuple[str, str]] = {
    "driver_before": ("לפני היציאה", (
        "<p>לקבל מראש פרטי אירוע – הפרטים מופיעים בדף זה (קרטונים, אנשי קשר, בעל אולם, בעל/ת אירוע, גישה ופריקה, סוג כלים ומיקום הפריקה).</p>"
        "<p>להתעדכן מול המשרד לגבי שינויים של הרגע האחרון.</p>"
    )),
    "driver_stage_1": ("שלב 1 – מהמטבח לרכב", (
        "<ol>"
        "<li>לקחת ארגז אחד בכל פעם.</li>"
        "<li>אם הקרטונים קלים, יציבים ולא גדושים – אפשר לסחוב אחד על השני בהצלבה.</li>"
        "<li>להרים כל ארגז בשתי ידיים.</li>"
        "<li>לשמור שהארגז יישאר ישר בהליכה ובהנחה.</li>"
        "<li>אם כבד – לבקש עזרה. לא לגרור.</li>"
        "<li>שקיות – לשים בתוך קרטון שלא ייקרעו.</li>"
        "<li>מוצרים לקירור/הקפאה – להוציא אחרונים מהמטבח וראשונים מהרכב, ולהכניס מיד לתוך המקרר/מקפיא של האולם.</li>"
        "</ol>"
    )),
    "driver_stage_2": ("שלב 2 – הנחה ברכב", (
        "<ol>"
        "<li>לשמור מראש מקום לסירים אם יש, לפי הגדלים.</li>"
        "<li>חם ליד חם וקר ליד קר, שלא יחמיץ או יימס וכדומה.</li>"
        "<li>צידניות וקרטונים סגורים קשיחים – אפשר אחד על השני.</li>"
        "<li>דברים עדינים – לא אחד על השני כלל. אסור לשים כבד על רך.</li>"
        "<li>למלא חללים ברכב בקרטון/שקיות כדי שלא יזוזו באמצע הנסיעה.</li>"
        "<li>לא לדחוס בכוח מה שלא נכנס – לחפש פתרון, אבל לא לדחוס, לכווץ ולהזיק.</li>"
        "</ol>"
    )),
    "driver_stage_3": ("שלב 3 – נסיעה", (
        "<ol>"
        "<li>להאט בסיבובים ובפסי האטה.</li>"
        "<li>לדאוג שלא תהיה שמש על האוכל כל הנסיעה.</li>"
        "<li>להדליק מזגן על טורבו כל הנסיעה והחנייה.</li>"
        "</ol>"
    )),
    "driver_stage_4": ("שלב 4 – מהרכב למקום האירוע", (
        "<ol>"
        "<li>לקחת בכל פעם ארגז אחד בלבד.</li>"
        "<li>אם הקרטונים קלים, יציבים ולא גדושים – אפשר לסחוב אחד על השני בהצלבה.</li>"
        "<li>להרים כל ארגז בשתי ידיים.</li>"
        "<li>לשמור את הארגז ישר גם בסחיבה וגם בהנחה.</li>"
        "<li>אם כבד – מבקשים עזרה מהמלצרים.</li>"
        "<li>לא לגרור.</li>"
        "<li><b>אין לבקש עזרה מבעלי השמחה בשום אופן.</b></li>"
        "<li>שקיות – יש לסחוב בתוך קרטון.</li>"
        "</ol>"
        "<p>האסתטיקה והמקצועיות של עובדי העסק הן חלק חשוב בנראות של העסק, ובפרט ברושם הראשוני.</p>"
        "<p>אם משהו נשבר, נשפך או איבד את צורתו – נפגעים השם והנראות של כל העסק, ולא רק המנה הספציפית.</p>"
        "<p><b>עדיף לקחת עוד 2 דקות בזהירות, מאשר שעתיים של תיקונים</b> (ולא תמיד ניתן לתקן) בגלל נזילה או מוצר שנשבר.</p>"
    )),
    "driver_stage_5": ("שלב 5 – הנחה במקום האירוע", (
        "<ol>"
        "<li>מוצרים לקירור/הקפאה – להכניס מיד למקרר/מקפיא.</li>"
        "<li>סירים שממשיכים לחימום – להדליק את הפלטה, לוודא שהיא עובדת ולהניח על הפלטה.</li>"
        "</ol>"
        "<ul>"
        "<li>לבדוק שהמקפיא עובד – אם לא, לחבר אותו ולבדוק שנדלק.</li>"
        "<li>לבדוק שהפלטה דולקת – אם לא, לחבר אותה ולבדוק שנדלקת.</li>"
        "<li>לספור ארגזים, להשוות לכמות הרשומה בדף ולוודא שהכל הגיע.</li>"
        "<li>לבדוק שהשתייה נמצאת במקרר – אם לא, להכניס למקפיא.</li>"
        "<li>לבדוק שהלחמניות הגיעו – אם לא, לעדכן מיד את מנהל המשרד.</li>"
        "</ul>"
        "<p>להניח ציוד רק במקום המוגדר, ובתיאום עם איש הקשר בשטח.</p>"
        "<p><b>אין לעזוב לפני ספירה חוזרת, השלמת הבדיקות ואישור איש הקשר.</b></p>"
        "<p>לאחר המסירה: להודיע לבעלי הקייטרינג שהמשלוח נמסר והכל סודר.</p>"
    )),
    "driver_return": ("הוראות למוביל חזור – מהאירוע לקייטרינג", (
        "<ol>"
        "<li>לקבל דף עם פירוט של המוצרים שאמורים לחזור לקייטרינג.</li>"
        "<li>מפות, כלי מלצר, סירים, טרמפוטים, שתייה סגורה, חד\"פ סגור וכו'.</li>"
        "<li>לבדוק על השולחנות, במטבח או בפינות שלא נשאר שום מוצר של הקייטרינג.</li>"
        "<li>לבדוק שלא חוזר לקייטרינג משהו שאינו של הקייטרינג.</li>"
        "<li>אם יש שאלה על מוצר מסוים – אפשר להתקשר למנהל המשרד לברר.</li>"
        "<li>לבדוק שכל כלי המלצר נארזו לפי המספור. אם חסר – לדווח מיד.</li>"
        "<li>לבדוק את מספר המפות.</li>"
        "<li>לבדוק שכל הצידניות חזרו.</li>"
        "<li>לא לדפוק באמצע הלילה – להשאיר בחוץ ולעדכן מיד טלפונית אם עונים.</li>"
        "</ol>"
    )),
}

DRIVER_STAGE_KEYS = ["driver_stage_1", "driver_stage_2", "driver_stage_3", "driver_stage_4", "driver_stage_5"]

# Return sheet: fixed item rows (with "returned" column) — editable list in settings.
DRIVER_SECTIONS: dict[str, tuple[str, list[str]]] = {
    "driver_return_fixed": ("פריטים קבועים בטבלת דף החזור", [
        "סירים", "טרמפוטים", "צידניות", "שתייה סגורה", "חד\"פ סגור",
    ]),
    "event_summary_questions": ("שאלות בדף סיכום האירוע", SUMMARY_QUESTIONS),
}


def driver_defaults() -> dict[str, list[str]]:
    return {key: list(lines) for key, (_title, lines) in DRIVER_SECTIONS.items()}


def driver_lines(db: Session, category: str) -> list[str]:
    """Caterer-edited lines for a list section, or the defaults until it was edited."""
    from app.models.lookup import LookupData

    rows = (
        db.query(LookupData)
        .filter(LookupData.category == category)
        .order_by(LookupData.display_order, LookupData.id)
        .all()
    )
    return [row.value for row in rows] if rows else list(DRIVER_SECTIONS[category][1])


def driver_title(key: str) -> str:
    return (DRIVER_TEXT_SECTIONS.get(key) or DRIVER_SECTIONS[key])[0]
