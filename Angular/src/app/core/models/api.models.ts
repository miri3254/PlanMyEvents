// ============================================
// API Response models - תואם FastAPI backend
// ללא תאימות לאחור - מבנה חדש בלבד
// ============================================

import { TableSettingGroup, TableSettingItem } from '../../models/menu.model';
import {
  MenuType,
  EventStatus,
  KosherType,
  UnitType,
  ToolCategory,
  ToolSubCategory,
  ProductCategory
} from './enums';

// ============================================
// Common interfaces
// ============================================

export interface ApiResponse<T> {
  items: T[];
  total: number;
  skip: number;
  limit: number;
}

export interface BaseEntity {
  id: number;
  created_at?: string;
  updated_at?: string;
}

// ============================================
// Event Owner
// ============================================

export interface EventOwnerCreate {
  name: string; // may be '' (owner with phone/email only, user 2026-11-30)
  phone?: string | null;
  email?: string | null;
  order?: number;
}

export interface ApiEventOwner extends BaseEntity {
  event_id: number;
  name: string;
  phone?: string;
  email?: string;
  order: number;
}

/** POST /events/price-preview — event form summary bar (server-calculated, nothing saved). */
export interface EventPricePreviewRequest {
  event_id?: number;
  menu_type?: string;
  guest_count: number;
  is_real_dishes: boolean;
}

export interface EventPricePart {
  label: string;
  amount: number;
  per_guest?: number | null;
  quantity?: number | null;
}

export interface EventPricePreview {
  estimated_total: number;
  parts: EventPricePart[];
  min_guests?: number | null;
  below_minimum: boolean;
  dishes_to_remove: number;
  prices_frozen: boolean;
  warnings: string[];
}

/** GET /document-texts/driver — caterer-editable driver sheet text (Settings default). */
export type EventDocumentKind = 'waiter' | 'packing' | 'shopping' | 'delivery' | 'return' | 'summary';
export type DocumentFormat = 'pdf' | 'docx' | 'xlsx';

export interface DriverTextSection {
  key: string;
  title: string;
  html: string;
  is_custom: boolean;
}

export interface DeliveryNoteTemplate extends BaseEntity {
  note: string;
  display_order: number;
}

export interface EventBoxCreate {
  box_type: string;
  quantity: number;
  notes?: string | null;
}

export interface ApiEventBox extends BaseEntity {
  event_id: number;
  box_type: string;
  quantity: number;
  notes?: string;
}

export interface ApiEventDeliveryNote extends BaseEntity {
  event_id: number;
  template_id: number;
  note: string;
}

// ============================================
// Event - מבנה חדש: menu_type, address+city, owners[]
// ============================================

export interface EventCreate {
  name: string;
  event_category?: string;
  menu_type: MenuType;
  date: string;                  // ISO format datetime
  event_time?: string | null;           // שעת האירוע
  hebrew_date?: string;
  guest_count: number;
  address?: string | null;
  city?: string | null;
  is_real_dishes?: boolean;      // כלים אמיתיים (לא חד"פ)
  is_morning_split?: boolean;    // פיצול בוקר (שבת)
  notes?: string;
  status?: EventStatus;
  owners?: EventOwnerCreate[];
  venue_name?: string | null;
  floor?: number;
  has_elevator?: boolean;
  access_code?: string | null;
  onsite_contact_name?: string | null;
  onsite_contact_phone?: string | null;
  hall_owner_name?: string | null;
  hall_owner_phone?: string | null;
  seating_sides?: SeatingSide[];        // מקומות וצורת סידור בכל צד באולם
  has_nearby_parking?: boolean;
  has_back_entrance?: boolean;
  requires_carts?: boolean;
  access_notes?: string | null;
  dishware_type?: string;
  delivery_contents_notes?: string | null;
  last_minute_items?: string | null;
  equipment_dropoff_location?: string | null;
  check_refrigerator?: boolean;
  check_freezer?: boolean;
  check_hot_plate?: boolean;
  connect_gas?: boolean;
  put_in_refrigerator?: boolean;
  put_in_freezer?: boolean;
  put_on_hot_plate?: boolean;
  count_boxes?: boolean;
  check_drinks?: boolean;
  check_rolls?: boolean;
  delivery_special_notes?: string | null;
  selected_delivery_note_template_ids?: number[];
  boxes?: EventBoxCreate[];
  /** Driver sheet text edited for this event: {key: html | null}; null = follow the Settings default. */
  driver_texts?: Record<string, string | null>;
}

export interface EventUpdate extends Partial<EventCreate> {
  final_price?: number;  // מחיר סופי (ניתן לעריכה)
  expected_updated_at?: string;  // 409 when the event was saved since then
}

/** What an event still has to take (amount above 0) or give back after it changed. */
export interface EventStockDifference {
  name: string;
  amount: number;
  unit: string;
}

export interface EventPriceUpdate {
  final_price: number;  // מחיר סופי
}

export interface EventStatusUpdate {
  status: EventStatus;
}

/** One meal of an event with several meals (user 2026-12-09). */
export interface ApiEventMeal {
  id: number;
  name: string;
  menu_type: string;
  menu_name?: string;
  status: string;
  date?: string;
  event_time?: string;
  guest_count: number;
  price: number;
  is_current: boolean;
}

export interface EventMealCreate {
  menu_type: string;
  guest_count?: number;
  date?: string;
  event_time?: string;
  name?: string;
}

export interface ApiEvent extends BaseEntity {
  name: string;
  parent_event_id?: number | null;
  meals?: ApiEventMeal[];
  meals_total_price?: number | null;
  event_category?: string;
  menu_type: MenuType;
  date: string;
  event_time?: string;
  hebrew_date?: string;
  day_sequence_number?: number;
  day_sequence_color?: string;
  guest_count: number;
  status: EventStatus;
  address?: string;
  city?: string;
  is_real_dishes?: boolean;  // כלים אמיתיים
  is_morning_split?: boolean;
  split_extra_charge?: number;
  stock_deducted_at?: string | null;  // set while the event's stock is taken
  stock_difference?: EventStockDifference[];  // not empty: the event changed after its stock went down
  // Pricing fields
  base_price_per_guest?: number;
  real_dishes_extra_per_guest?: number;  // תוספת כלים אמיתיים
  calculated_price?: number;  // מחיר מחושב אוטומטית
  final_price?: number | null;  // מחיר סופי (ניתן לעריכה)
  discount_percent?: number;  // אחוז הנחה
  discount_amount?: number;  // סכום ההנחה
  total_price?: number;  // legacy
  notes?: string;
  venue_name?: string;
  floor?: number;
  has_elevator?: boolean;
  access_code?: string;
  onsite_contact_name?: string;
  onsite_contact_phone?: string;
  hall_owner_name?: string;
  hall_owner_phone?: string;
  seating_sides?: SeatingSide[];        // מקומות וצורת סידור בכל צד באולם
  has_nearby_parking?: boolean;
  has_back_entrance?: boolean;
  requires_carts?: boolean;
  access_notes?: string;
  dishware_type?: string;
  delivery_contents_notes?: string;
  last_minute_items?: string;
  equipment_dropoff_location?: string;
  check_refrigerator?: boolean;
  check_freezer?: boolean;
  check_hot_plate?: boolean;
  connect_gas?: boolean;
  put_in_refrigerator?: boolean;
  put_in_freezer?: boolean;
  put_on_hot_plate?: boolean;
  count_boxes?: boolean;
  check_drinks?: boolean;
  check_rolls?: boolean;
  delivery_special_notes?: string;
  selected_delivery_note_template_ids?: number[];
  boxes?: ApiEventBox[];
  driver_texts?: Record<string, string>;
  delivery_notes?: ApiEventDeliveryNote[];
  total_boxes?: number;
  // חישובים אוטומטיים
  waiter_count?: number;
  table_count?: number;
  dishes?: ApiEventDish[];
  owners?: ApiEventOwner[];
  tray_selections?: ApiEventTraySelection[];
  calculation_settings?: EventCalculationSettings;
  has_calculation_snapshot?: boolean;
  warnings?: string[];                  // אזהרות עסקיות (לא חוסמות)
}

// ============================================
// Event Dish - כולל snapshot prices ו-draft status
// ============================================

export interface EventDishCreate {
  serving_mode?: "personal" | "central" | null;
  dish_id: number;
  sub_meal_id?: number;
  category_id?: number;
  quantity?: number;  // missing → server computes ceil(guests / serving size)
  is_upgrade?: boolean;
  is_gift?: boolean;
  extra_charge?: number;
  notes?: string;
}

export interface ApiEventDish extends BaseEntity {
  serving_mode?: "personal" | "central" | null;
  event_id: number;
  dish_id: number;
  sub_meal_id?: number;
  category_id?: number;
  quantity: number;
  is_upgrade: boolean;
  is_gift: boolean;
  extra_charge?: number;
  notes?: string;
  is_draft: boolean;                   // טיוטה = true, אושר = false
  snapshot_base_price?: number;        // מחיר עלות ברגע האישור - לא משתנה!
  snapshot_client_price?: number;      // מחיר ללקוח ברגע האישור - לא משתנה!
  current_base_price?: number;         // מחיר עלות נוכחי של המנה (fallback)
  // Joined fields
  dish_name?: string;
  dish_kosher_type?: KosherType;
  category_name_hebrew?: string;
}

// ============================================
// Event Tray Selection (למגשי אירוח)
// ============================================

export interface ApiEventTraySelection extends BaseEntity {
  event_id: number;
  dish_id: number;
  category_id?: number;
  tray_count: number;
  price_per_tray?: number;
  cost_per_tray?: number | null;
  notes?: string;
}

// ============================================
// Dish
// ============================================

export interface DishCreate {
  name: string;
  description?: string | null;
  kosher_type?: KosherType;
  base_price?: number | null;
  client_price?: number | null;
  serving_size?: number | null;   // guests; null = unknown
  yield_quantity?: number | null; // e.g. 2
  yield_unit?: string | null;     // e.g. "גסטרונום" (lookup dish_yield_units)
  notes?: string | null;          // internal recipe notes
  serving_description?: string | null;
  waiter_notes?: string | null;
  dish_type?: string | null;      // סוג מנה (המוציא / סלט / ...) – ברירת מחדל לצירוף כלים
  is_active?: boolean;
}

export interface DishUpdate extends Partial<DishCreate> {}

export interface ApiDishMenuMappingInfo {
  mapping_id: number;
  category_id: number;
  category_name_hebrew: string;
  menu_type: string;
  template_name: string;
  sub_meal_name?: string;
  is_upgrade: boolean;
  extra_charge?: number;
  display_order: number;
}

export interface ApiDish extends BaseEntity {
  name: string;
  description?: string;
  kosher_type: KosherType;
  base_price?: number;
  client_price?: number;
  serving_size: number | null;
  yield_quantity?: number | null;
  yield_unit?: string | null;
  notes?: string | null;
  serving_description?: string;
  kosher_warning?: string | null;  // the recipe holds both meat and dairy products
  waiter_notes?: string;
  dish_type?: string | null;
  is_active: boolean;
  ingredients?: DishIngredient[];
  equipment?: DishEquipment[];
  serving_dishes?: DishServingDish[];
  menu_mappings?: ApiDishMenuMappingInfo[];
}

export interface DishIngredient extends BaseEntity {
  dish_id?: number;
  product_id?: number;
  quantity: number | null;  // null = missing in the source recipe
  unit: string | null;
  name?: string;
  is_serving_component: boolean;
  note?: string | null;
  product?: ApiProduct;
}

export interface DishEquipment extends BaseEntity {
  dish_id?: number;
  tool_id: number;
  quantity: number;
  name?: string;
  tool?: ApiTool;
}

export interface DishServingDish extends BaseEntity {
  dish_id?: number;
  tool_id?: number;
  quantity: number;
  name?: string;
  tool?: ApiTool;
}

// ============================================
// Product
// ============================================

export interface ProductCreate {
  drink_type?: 'pepsi' | 'pepsi_max' | 'orange_flavored' | 'water' | 'soda' | null;
  name: string;
  category: string;
  unit?: string;
  package_quantity?: number;
  price_per_unit?: number;
  estimated_price?: number;
  quantity_in_stock?: number;
  min_stock_level?: number;
  supplier?: string | null;
  brand?: string | null;
  barcode?: string | null;
  notes?: string | null;
  description?: string | null;
  kosher_type?: KosherType;
}

export interface ProductUpdate extends Partial<ProductCreate> {}

export interface ApiProduct extends BaseEntity {
  drink_type?: ProductCreate['drink_type'];
  name: string;
  category: string;
  unit: string;
  package_quantity?: number;
  price_per_unit?: number;
  estimated_price?: number;
  quantity_in_stock?: number;
  min_stock_level?: number;
  inventory_status?: string;     // מחושב בבקאנד: במלאי / מלאי נמוך / אין במלאי
  supplier?: string;
  brand?: string;
  barcode?: string;
  notes?: string;
  description?: string;
  kosher_type?: KosherType;
}

// ============================================
// Tool
// ============================================

export interface ToolCreate {
  name: string;
  brand?: string | null;
  category: string;
  sub_category?: string | null;
  quantity_in_stock?: number;
  min_stock_level?: number;
  price_per_unit?: number;
  package_quantity?: number;
  package_price?: number | null;
  description?: string | null;
  color?: string;
  size?: string;
}

export interface ToolUpdate extends Partial<ToolCreate> {}

export interface ApiTool extends BaseEntity {
  name: string;
  brand?: string;
  category: string;
  sub_category?: string;
  quantity_in_stock?: number;
  min_stock_level?: number;
  price_per_unit?: number;
  package_quantity?: number;
  package_price?: number | null;
  inventory_status?: string;     // מחושב בבקאנד: במלאי / מלאי נמוך / אין במלאי
  description?: string;
  color?: string;
  size?: string;
}

// ============================================
// Lookup - תואם FastAPI /lookup endpoint
// ============================================

export interface LookupData {
  menu_types: string[];
  event_categories: string[];
  kosher_types: string[];
  measurement_units: string[];
  product_categories: string[];
  inventory_statuses: string[];
  event_statuses: string[];
  tool_categories: string[];
  tool_sub_categories: string[];
}

// Generic lookup value used by components
export interface LookupValue {
  label: string;
  value: string;
}

// ============================================
// Dashboard - Basic Stats
// ============================================

export interface DashboardStats {
  total_events: number;
  upcoming_events: number;
  active_dishes: number;
  low_stock_products: number;
  total_products: number;
  total_tools: number;
  total_dishes: number;
  low_stock_tools: number;
  events_this_month: number;
  events_by_status: { [key: string]: number };
}

export interface UpcomingEvent {
  id: number;
  name: string;
  date: string;
  event_time?: string;
  hebrew_date?: string;
  menu_type: MenuType;
  guest_count: number;
  status: EventStatus;
  address?: string;
  city?: string;
}

export interface LowStockAlert {
  id: number;
  name: string;
  category: string;
  quantity_in_stock: number;
  min_stock_level: number;
  inventory_status: string;
}

export interface LowStockResponse {
  products: LowStockAlert[];
  tools: LowStockAlert[];
}

// ============================================
// Dashboard - Profitability Models
// ============================================

export interface EventProfitability {
  event_id: number;
  event_name: string;
  event_date?: string;
  guest_count: number;
  menu_type?: string;
  status?: string;
  
  // Revenue (what client paid)
  revenue: number;
  
  // Costs breakdown
  food_cost: number;
  equipment_cost: number;
  
  // Profitability
  total_cost: number;
  gross_profit: number;
  profit_margin_percent: number;
  profit_per_guest: number;
}

export interface MonthlyProfitSummary {
  year: number;
  month: number;
  month_name: string;
  
  // Event counts
  total_events: number;
  completed_events: number;
  total_guests: number;
  
  // Financials
  total_revenue: number;
  total_cost: number;
  gross_profit: number;
  profit_margin_percent: number;
  
  // Averages
  avg_revenue_per_event: number;
  avg_profit_per_event: number;
  avg_revenue_per_guest: number;
}

export interface ExpenseBreakdown {
  category: string;
  amount: number;
  percentage: number;
  item_count: number;
  color?: string;
}

export interface ProfitabilityDashboard {
  // Period info
  period_start: string;
  period_end: string;
  period_label: string;
  
  // Overview KPIs
  total_revenue: number;
  total_cost: number;
  total_profit: number;
  profit_margin_percent: number;
  
  // Comparisons
  revenue_vs_last_period: number | null;
  profit_vs_last_period: number | null;
  events_vs_last_period: number | null;
  
  // Event stats
  total_events: number;
  completed_events: number;
  total_guests: number;
  avg_revenue_per_event: number;
  avg_profit_per_event: number;
  avg_profit_per_guest: number;
  
  // Top performers
  most_profitable_event?: EventProfitability;
  highest_margin_event?: EventProfitability;
  
  // Detailed data
  expense_by_category: ExpenseBreakdown[];
  monthly_trends: MonthlyProfitSummary[];
  events_profitability: EventProfitability[];

  // Forecast: approved upcoming events, not part of the income above
  forecast_revenue?: number;
  forecast_events?: number;
  forecast_guests?: number;
}

export interface InventorySummary {
  total_products: number;
  total_value: number;
  
  low_stock_count: number;
  out_of_stock_count: number;
  healthy_stock_count: number;
  negative_stock_count?: number;
  
  value_by_category: ExpenseBreakdown[];
  low_stock_items: LowStockAlert[];
  out_of_stock_items: LowStockAlert[];
}

export interface RevenueChartData {
  labels: string[];
  revenue_data: number[];
  cost_data: number[];
  profit_data: number[];
  event_count_data: number[];
}

export interface ExpenseChartData {
  labels: string[];
  values: number[];
  colors: string[];
}

// ============================================
// Shopping & Equipment Lists
// ============================================

export interface ShoppingListItem {
  product_id?: number;
  name: string;
  quantity: number;
  unit: string;
  estimated_price: number;
  category?: string;
  formula_label?: string;
  source_type?: string;
  raw_quantity?: number;
  quantity_in_stock?: number;
  need_to_buy_quantity?: number;
  packages_to_buy?: number;
}

export interface ShoppingListResponse {
  event_id: number;
  event_name: string;
  items: ShoppingListItem[];
  total_estimated_price: number;
}

export interface EquipmentListItem {
  tool_id?: number;
  name: string;
  quantity: number;
  category?: string;
  available_in_stock?: number;
  need_to_buy?: number;
  formula_label?: string;
  source_type?: string;
  raw_quantity?: number;
  is_reusable?: boolean;
  reserved_quantity?: number;
  available_after_reservations?: number;
  shortage?: number;
}

export interface EquipmentListResponse {
  event_id: number;
  event_name: string;
  items: EquipmentListItem[];
}

/** צד באולם: שם הצד, מספר מקומות וצורת סידור (מזרח / מרובע / ארוכים...) */
export interface SeatingSide {
  side: string;
  places: number | null;
  arrangement: string;
}

/** שתייה אחרת: כמות ידנית והערות (בקשת בעל הקייטרינג) */
export interface OtherDrink {
  name: string;
  quantity: number | null;
  notes?: string;
  unit?: string;
}

/** The per-guest set of one event: another set (kind_id), or its own rows (items). */
export interface EventTableSetting { group: TableSettingGroup; kind_id?: number | null; items?: TableSettingItem[] | null; }

/** What the event really uses, and where it comes from. */
export interface EventTableSettingView {
  group: TableSettingGroup; source: 'event' | 'menu' | 'profile' | 'default'; name: string; menu_name: string;
  edited: boolean; kind_id: number | null; items: TableSettingItem[];
}

export interface EventCalculationSettings {
  drinks_enabled: boolean;
  drink_types?: Record<string, boolean>;
  orange_flavored_mode: 'orange' | 'flavored' | 'both';
  rolls_enabled: boolean;
  roll_splits?: RollSplit[];
  table_shape: 'square' | 'round' | 'rectangle';
  tablecloth_tool_id?: number;
  use_rectangular_for_square: boolean;
  table_overrides?: Array<Record<string, unknown>>;
  event_tool_set_items?: EventToolSetItem[];   // only older events; replaced by table_setting
  table_setting?: EventTableSetting | null;    // null = by the menu
  /** 2026-11-30: {rows: [{shape, quantity, mode: 'add'|'replace', name?}]}; older events: {rectangle, square, extra}. */
  tablecloth_split?: {
    rows?: { shape: string; quantity: number | null; mode: 'add' | 'replace'; name?: string }[];
    rectangle?: number; square?: number; extra?: { name: string; quantity: number | null }[];
  } | null;
  tray_tablecloths?: number | null;     // מפות באירוע מגשים; null = לפי התפריט, ואם אין בו, ברירת המחדל מההגדרות
  desserts_enabled?: boolean;           // קינוחים; הבחירה והמחיר ב-EventCalculationSummary.desserts
  other_drinks?: OtherDrink[] | null;   // שתייה אחרת
  dish_order_quantities?: Record<string, number | null> | null; // כמות להזמנה ידנית (פשטידות בשולחן מתוק)
  portions_per_guest?: number | null;                           // מנות לאדם באירוע הזה; null = לפי ההגדרות
  full_setting?: boolean | null;                                // שולחן מתוק: עריכה לכל הסועדים, בתוספת תשלום לשולחן
  quantity_overrides?: Record<string, number | null> | null;    // כמות שהוזנה באירוע במקום החישוב, לפי override_key
  extra_products?: ExtraProduct[] | null;                       // מוצרים שנוספו לאירוע
  credit_card_enabled: boolean;
  credit_card_amount?: number | null;
  credit_card_installments?: number;
  credit_card_rate?: number | null;
  credit_card_vat_multiplier?: number;
  notes?: string;
}

export interface ExtraProduct {
  product_id: number | null;
  name: string;
  quantity: number | null;
  unit: string;
  notes?: string | null;
}

export interface RollSplit {
  name: string;
  percent: number;
  quantity?: number | null;
  product_id?: number | null;
  source?: 'product' | 'manual';
  price_per_unit?: number | null;
}

export interface EventToolSetItem {
  tool_id: number | null;
  quantity_per_guest: number;
  is_reusable?: boolean;
}

export interface CalculationRequirement {
  source_type: string;
  item_type: 'product' | 'tool';
  name: string;
  quantity: number;
  unit: string;
  formula_label?: string;
  details?: Record<string, unknown>;     // פירוט החישוב מהשרת (בסיס, ספייר, מקור)
  raw_quantity?: number;
  product_id?: number;
  tool_id?: number;
  category?: string;
  is_reusable: boolean;
  available_in_stock: number;
  reserved_quantity: number;
  available_after_reservations: number;
  shortage: number;
  need_to_buy_quantity: number;
  estimated_price?: number;       // disposable tools: whole units × unit price
  package_quantity?: number | null;
  packages_to_buy?: number;
  override_key?: string | null;        // null = the quantity is not typed on this row
  computed_quantity?: number | null;   // what the calculation gave, when a quantity was typed
}

/** Settings → חישובים. The server's defaults are the client's workbook. */
export type CalculationProfile = 'regular' | 'sweet' | 'shabbat' | 'shabbat_split';
/** One number for every calculation row, by the key of the row. */
export type RowAmounts = Record<string, number | null>;
/** A calculation row: the menus linked to it are counted by its numbers. split_to = the row of a split morning meal. */
export interface MenuCalculationRow { key: string; name: string; kind: CalculationProfile; split_to: string; }
export interface MenuLink { id: number; name: string; row: string; is_tray_menu: boolean; }
export interface WaiterRule { guests: number | null; disposable: number | null; real: number | null; }
export interface DrinkRule { key: string; name: string; round: 'up' | 'down'; portions_per_bottle: RowAmounts; product_id: number | null; }
export interface SweetDishRule { key: string; name: string; dish_ids: number[]; portions_per_unit: number | null; }
export interface GarnishRule {
  key: string; name: string; factor: number | null; divisor: number | null; unit: string; group: string; audience_fraction: number | null;
  product_id?: number | null;
}
export type FixedItemGroup = 'extras' | 'spare' | 'waiter_event' | 'waiter_each';
export interface FixedItemRule {
  key: string; group: FixedItemGroup; name: string; quantity: number | null; unit: string;
  basis: 'event' | 'table' | 'waiter' | 'guest' | 'beyond_setting'; per: number | null;
  menus: string[]; menu_ids: number[]; dish_ids: number[]; keywords: string; kosher: string[];
  product_id: number | null; tool_id: number | null; notes: string;
}
export interface MeatKind { key: string; name: string; portions_per_unit: number | null; unit: string; }
/** What happens to a part of a unit; "none" (stays a part) only for the garnishes. */
export type RoundingMode = 'up' | 'nearest' | 'down' | 'none';
export type RoundingKey = 'rolls' | 'tablecloths' | 'crackers' | 'dishes' | 'garnishes' | 'waiters' | 'meat';
export interface SettingPrice { price: number | null; per: number | null; }
export interface CalculationConfig {
  menu_rows: MenuCalculationRow[];
  default_row: string;
  tables: { guests_per_table: number | null; sweet_share: number | null };
  portions: { sweet: number | null; tray: number | null };   // מנות לאדם; במגשים 0 = לא מחושב
  waiters: Record<string, WaiterRule>;
  drinks: { items: DrinkRule[]; multipliers: RowAmounts };
  tablecloths: { portions_per_cloth: RowAmounts; multipliers: RowAmounts; spare_per: number | null };
  rolls: { per_portion: RowAmounts; product_id: number | null };
  crackers: { portions_per_pack: RowAmounts; product_id: number | null };
  sweet_dishes: SweetDishRule[];
  garnishes: GarnishRule[];
  meat: MeatKind[];
  rounding: Record<RoundingKey, RoundingMode>;
  fees: { percent: number | null; vat_percent: number | null; max_installments: number | null };
  setting_prices: { tray: SettingPrice; regular: SettingPrice; sweet_full_table: number | null };
  shopping: { reserve_percent: number | null };
  events: { guest_change_days: number | null };
  general: { upcoming_days: number | null; trend_months: number | null; backups_kept: number | null };
  serving_texts: { rolls_vessel: string; crackers_vessel: string; central_rule: string };
  fixed_items: FixedItemRule[];
}
/** What the lists of Settings are connected to. */
export interface CalculationUsage {
  dishes: { id: number; name: string }[];
  sweet_menu_dishes: number[];                                // dishes of the sweet table menus
  menu_amounts: { dish_id: number; menus: string[] }[];       // menus that set their own amount, which wins over the list
  meat_dishes: Record<string, string[]>;                      // kind of meat -> names of the dishes that use it
}
export interface CalculationConfigResponse { config: CalculationConfig; defaults: CalculationConfig; menus: MenuLink[]; updated_drafts: number; }

/** Settings → קינוחים */
export type DessertPricingMode = 'included' | 'per_guest' | 'per_unit' | 'per_event';

export interface DessertItem {
  id: number | null;                 // negative = new
  name: string;
  product_id?: number | null;        // null = a product of the same name
  units_per_guest?: number | null;   // null = an equal part of the common total
  client_price: number;
  is_default: boolean;
}

export interface DessertSetItem {
  dessert_id: number;                // of DessertItem; negative for a dessert that is not saved yet
  percent: number | null;            // of the guests, rounded up; null = an equal part of what is left
}

export interface DessertSet {
  id: number | null;                 // null or negative = new
  name: string;
  is_default: boolean;
  items: DessertSetItem[];
}

export interface DessertSetPreview {
  set_id: number | null;
  total: number;
  quantities: Record<number, number>;
}

export interface DessertConfig {
  per_guest: number;
  pricing_mode: DessertPricingMode;
  price: number;
  items: DessertItem[];
  sets: DessertSet[];
  updated_drafts?: number;
}

export interface EventDessertOption {
  id: number;
  name: string;
  selected: boolean;
  quantity: number;
  manual: boolean;
  percent?: number | null;
  client_price: number;
}

export interface EventDessertsSummary {
  enabled: boolean;
  per_guest: number;
  set_id?: number | null;
  sets?: { id: number; name: string }[];
  pricing_mode: DessertPricingMode;
  pricing_label: string;
  total_quantity: number;
  client_charge: number;
  charge_formula: string;
  options: EventDessertOption[];
}

export interface EventDessertsUpdate {
  enabled: boolean;
  set_id?: number | null;            // null = the default set
  selected_ids?: number[] | null;    // left out = keep the event's choice; null = the desserts of the set
  quantities?: Record<number, number | null>;
}

export interface EventCalculationSummary {
  desserts?: EventDessertsSummary | null;
  table_setting?: EventTableSettingView | null;
  /** Sweet table and tray menus only. */
  portions_per_guest?: { kind: 'sweet' | 'tray'; value: number; default: number; typed: boolean } | null;
  event_id: number;
  event_name: string;
  settings?: EventCalculationSettings;
  has_approved_snapshot: boolean;
  waiter_count: number;
  table_count: number;
  production_cost?: number | null;
  disposable_tools_cost?: number;   // part of production_cost
  desserts_cost?: number;           // part of production_cost
  estimated_profit?: number | null;
  revenue?: number | null;
  table_formula_label?: string | null;
  waiter_formula_label?: string | null;
  menu_row?: { key: string; name: string; linked: boolean } | null;  // the calculation row that counts this event
  computed_waiter_count?: number;      // before a number typed in the event
  computed_table_count?: number;
  max_installments?: number;
  fee_percent?: number;
  drink_options?: { key: string; name: string }[];
  fixed_items?: { group: FixedItemGroup; name: string; quantity: number; unit: string; formula_label: string; notes: string }[];
  product_requirements: CalculationRequirement[];
  tool_requirements: CalculationRequirement[];
  charge_requirements: Array<{ source_type: string; name: string; amount: number; formula_label?: string }>;
  warnings: string[];
  formula_trace: Array<Record<string, unknown>>;
}

export interface DishServingSet {
  id?: number;
  dish_id?: number;
  name: string;
  set_type: 'serving' | 'packaging';
  is_default: boolean;
  dishware_type?: string;
  serving_mode?: 'personal' | 'central';
  notes?: string;
  template_id?: number | null;     // מקושר לצירוף כלים מההגדרות (הכלים מגיעים מהצירוף)
  template_name?: string | null;
  items: Array<{ id?: number; tool_id?: number; name?: string; quantity: number; quantity_basis: QuantityBasis; is_reusable?: boolean }>;
}

/** auto = לפי צורת ההגשה: אישי לכל מקום ערוך, מרכזי כלי לכל שולחן. */
export type QuantityBasis = 'auto' | 'event' | 'table' | 'guest' | 'dish_unit' | 'tray' | 'place_setting' | 'serving_group';

/** צירוף כלים (הגדרות) – כלים מהמלאי לחד פעמי ו/או לאמיתי, הגשה אישית או מרכזית. */
export interface ServingTemplateItem {
  id?: number;
  tool_id: number | null;
  tool_name?: string | null;
  dishware_type: 'disposable' | 'real';
  quantity: number;
  quantity_basis: QuantityBasis;
}

export interface ServingTemplate {
  id?: number;
  name: string;
  serving_mode: 'personal' | 'central';
  notes?: string | null;
  used_by_dishes?: number;
  used_by_dish_names?: string[];
  dish_types?: string[];
  items: ServingTemplateItem[];
}

/** ברירת מחדל לפי סוג מנה – ערכה להגשה אישית וערכה להגשה מרכזית (2026-12-09). */
export interface DishTypeDefault {
  dish_type: string;
  personal_template_id: number | null;
  central_template_id: number | null;
}

export type ServingMode = 'personal' | 'central';

export interface DishCalculationRule {
  id?: number;
  dish_id?: number;
  rule_type: string;
  product_id?: number;
  name?: string;
  params?: Record<string, unknown>;
  replaces_ingredient_product_id?: number;
  is_active: boolean;
}

// ============================================
// Query Parameters
// ============================================

export interface EventsQueryParams {
  status?: EventStatus;
  menu_type?: MenuType;
  from_date?: string;
  to_date?: string;
  search?: string;
  skip?: number;
  limit?: number;
}

export interface DishesQueryParams {
  kosher_type?: KosherType;
  is_active?: boolean;
  search?: string;
  skip?: number;
  limit?: number;
}

export interface ProductsQueryParams {
  inventory_status?: string;
  category?: string;
  search?: string;
  skip?: number;
  limit?: number;
}

export interface ToolsQueryParams {
  inventory_status?: string;
  category?: string;
  sub_category?: string;
  search?: string;
  skip?: number;
  limit?: number;
}

export interface WorkbookPreset {
  key: string; name: string; factor: number; divisor: number; unit: string | null;
  sheet: string; cell: string; group: string; audience_fraction: number; product_id?: number | null;
}

/** GET /events/{id}/approval-check */
export interface EventApprovalCheck {
  event_id: number;
  tool_shortages: { name: string; needed: number; available: number; shortage: number; kind: string }[];
  food_shortages: { name: string; needed: number; available: number; shortage: number; unit: string }[];
  timing_messages: string[];
  dishes_without_recipe: string[];
  quota_warnings?: string[];
  stock_rule: string;
  has_issues: boolean;
}

/** When stock is taken for an approved event (Settings). */
export interface StockTiming {
  mode: 'next_day' | 'before' | 'at' | 'after';
  hours: number;
  description?: string;
}
