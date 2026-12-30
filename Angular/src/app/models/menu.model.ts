export type TableSettingGroup = 'disposable' | 'real' | 'tray';
export interface TableSettingItem { name: string; tool_id: number | null; quantity: number; quantity_basis: 'place_setting' | 'serving_group'; }
/** A set of per-guest tools (GET /table-settings). A menu without a choice uses the default of the group. */
export interface TableSettingKind { id: number; name: string; group: TableSettingGroup; is_default: boolean; items: TableSettingItem[]; menu_names: string[];
  /** Keys of the calculation rows whose menus get this set by themselves. */
  default_profiles: string[]; }
import { KosherType } from '../core/models/enums';

// ============================================
// Menu Models - תואם FastAPI app/schemas/menu.py
// ============================================

export interface MenuTemplate {
  disposable_setting_id?: number | null;  // TableSettingKind.id; null = the default set
  real_setting_id?: number | null;
  tray_setting_id?: number | null;
  tablecloth_profile?: string;   // the key of its category in Settings
  calculation_kind?: 'regular' | 'sweet' | 'shabbat' | 'tray';  // the kind of that category
  category_key?: string;
  category_name?: string;
  id?: number;
  name: string;
  description?: string;
  min_guests: number;
  base_price_per_guest?: number;   // null עבור תפריטי מגשים
  real_dishes_extra_per_guest?: number;  // תוספת כלים אמיתיים לסועד
  is_tray_menu: boolean;
  kosher_type?: KosherType;        // בשרי/חלבי/פרווה
  setting_surcharge?: boolean | null; // תוספת עריכה בתשלום; null = רק בתפריט מגשים
  tray_tablecloths?: number | null;   // מפות לכל אירוע מגשים; null = ברירת המחדל מההגדרות
  sub_meals?: MenuSubMeal[];
  categories?: MenuCategory[];
  created_at?: string;
  updated_at?: string;
}

export interface MenuSubMeal {
  id?: number;
  template_id?: number;
  name: string;                    // "ליל שבת", "סעודת שבת בוקר"
  display_order: number;
  categories?: MenuCategory[];
}

export interface MenuCategory {
  id?: number;
  template_id?: number;
  sub_meal_id?: number;
  name: string;                    // מפתח פנימי: salads, fish, etc.
  name_hebrew: string;             // שם תצוגה: "סלטים", "דגים"
  description?: string;            // מידע על מכסה: "2 לבחירה - חצי סלמון חצי מושט"
  display_order: number;
  quota?: number;                  // מגבלת בחירה (null = ללא הגבלה)
  quota_description?: string;      // "2 לבחירה", "1 בחירה"
  guest_count_rules?: Record<string, { quota: number }>; // כללים דינמיים: {"above_80": {"quota": 3}}
  is_required: boolean;
  tray_quantity?: number;          // כמות ליחידת מגש
  tray_price?: number;             // מחיר למגש
  tray_cost?: number;              // עלות פנימית למגש
  units_per_guest?: number | null; // יחידות לסועד מכל הקטגוריה, מתחלק בין המנות שנבחרו
  dish_mappings?: DishMenuMapping[];
}

export interface DishMenuMapping {
  default_serving_mode?: "personal" | "central" | null;
  id?: number;
  dish_id: number;
  category_id: number;
  is_upgrade: boolean;             // האם מנה פרימיום
  extra_charge?: number;           // תוספת מחיר לשדרוג
  units_per_guest?: number | null;  // כמות למנה הזו; ריק = לפי הקטגוריה
  shares_with_id?: number | null;   // מתחלקת בכמות עם מנה אחרת בתפריט (המזהה של אותה שורה)
  tray_quantity?: number | null;    // מגש של המנה הזו; ריק = לפי הקטגוריה
  tray_price?: number | null;
  tray_cost?: number | null;
  tray_packaging?: string | null;
  display_order: number;
  // Joined fields from response
  dish_name?: string;
  dish_kosher_type?: KosherType;
  dish_type?: string | null;
  tray_guests?: string | null;      // מהמנה: לכמה סועדים מגש מספיק
  tray_portions?: number | null;    // מהמנה: כמה מנות מגש מכיל
  dish_client_price?: number;
  dish_serving_size?: number;
  dish_description?: string;
}

export interface MenuTemplateCreate {
  disposable_setting_id?: number | null;  // TableSettingKind.id; null = the default set
  real_setting_id?: number | null;
  tray_setting_id?: number | null;
  name: string;
  description?: string | null;
  min_guests?: number;
  base_price_per_guest?: number | null;
  real_dishes_extra_per_guest?: number | null;  // תוספת כלים אמיתיים
  is_tray_menu?: boolean;
  kosher_type?: string;  // בשרי/חלבי/פרווה
  setting_surcharge?: boolean | null;
  tray_tablecloths?: number | null;
  tablecloth_profile?: string;  // the key of its category in Settings
}

export interface MenuTemplateUpdate extends Partial<MenuTemplateCreate> {}

export interface MenuCategoryCreate {
  template_id?: number;
  sub_meal_id?: number;
  name: string;
  name_hebrew: string;
  description?: string;
  display_order?: number;
  quota?: number;
  quota_description?: string;
  is_required?: boolean;
  tray_quantity?: number;
  tray_price?: number;
  tray_cost?: number;
  units_per_guest?: number | null;
}

export interface MenuCategoryUpdate extends Partial<MenuCategoryCreate> {}

export interface DishMenuMappingCreate {
  default_serving_mode?: "personal" | "central" | null;
  dish_id: number;
  category_id: number;
  is_upgrade?: boolean;
  extra_charge?: number;
  units_per_guest?: number | null;  // כמות למנה הזו; ריק = לפי הקטגוריה
  shares_with_id?: number | null;   // מתחלקת בכמות עם מנה אחרת בתפריט (המזהה של אותה שורה)
  tray_quantity?: number | null;    // מגש של המנה הזו; ריק = לפי הקטגוריה
  tray_price?: number | null;
  tray_cost?: number | null;
  tray_packaging?: string | null;
  display_order?: number;
}

// Category dishes response - תואם CategoryDishesResponse בבקאנד
export interface CategoryDishesResponse {
  category_id: number;
  category_name: string;
  category_name_hebrew: string;
  quota?: number;
  quota_description?: string;
  standard_dishes: DishMenuMapping[];   // is_upgrade = false
  upgrade_dishes: DishMenuMapping[];    // is_upgrade = true
}
