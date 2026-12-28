import { MenuCalculationRow } from '../../core/models/api.models';
import { TableSettingKind } from '../../models/menu.model';

/**
 * The default set of a calculation row that has none of its own: the set of its kind (sweet table / Shabbat),
 * else the default of the group. The server decides the same way (table_setting_rules.profile_keys).
 */
export function inheritedSetting(kinds: TableSettingKind[], row: MenuCalculationRow | undefined): TableSettingKind | undefined {
  const shared = row?.kind.startsWith('shabbat') ? 'shabbat' : row?.kind === 'sweet' ? 'sweet' : '';
  return kinds.find(kind => shared && shared !== row!.key && kind.default_profiles.includes(shared)) || kinds.find(kind => kind.is_default);
}

/** kinds: the sets of one group. */
export function settingOfRow(kinds: TableSettingKind[], row: MenuCalculationRow | undefined): TableSettingKind | undefined {
  return kinds.find(kind => row && kind.default_profiles.includes(row.key)) || inheritedSetting(kinds, row);
}
