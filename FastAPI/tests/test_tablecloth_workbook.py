from copy import deepcopy
from fractions import Fraction
from math import ceil
import importlib
import json

import pytest
from sqlalchemy import create_engine, text
from alembic.migration import MigrationContext
from alembic.operations import Operations
from tests.test_event_calculations import db, event
from app.models.menu import MenuTemplate
from app.services.event_calculation_service import EventCalculationService
from app.services.calculation_config import DEFAULTS, CalculationConfigService
from app.services.tablecloth_rules import calculate_tablecloths
from app.services.menu_service import MenuService
from app.schemas.calculation import EventCalculationSettingsUpdate

# Original workbook C3:C5, independently evaluated in the assertion below.
FORMULAS = {'regular': 'C2/8', 'sweet': 'C2/2/8', 'shabbat': 'C2/8*2'}


@pytest.mark.parametrize('guests', [0, 1, 8, 9, 48, 49, 65, 70, 80, 300])
@pytest.mark.parametrize('profile', FORMULAS)
def test_original_formulas_and_spares(db, guests, profile):
    db.add(MenuTemplate(name='תפריט בדיקה', menu_type='TEST', tablecloth_profile=profile))
    row = event(db, guests=guests, category='שבת שבע ברכות')
    row.menu_type = 'TEST'
    db.commit()
    service = EventCalculationService(db)
    service.update_settings(row.id, EventCalculationSettingsUpdate(table_shape='square', use_rectangular_for_square=True))
    cloth = next(r for r in service.summarize(row).tool_requirements if r.source_type == 'tablecloths')
    raw = eval(FORMULAS[profile], {'__builtins__': {}}, {'C2': Fraction(guests)})
    base = ceil(raw)
    assert cloth.raw_quantity == float(raw)
    assert cloth.quantity == base + ceil(Fraction(base, 6))
    assert cloth.details['profile'] == profile


def test_template_rule_survives_rename_and_category_does_not_control_it(db):
    menu = MenuTemplate(name='שבת', menu_type='SHABBAT', tablecloth_profile='regular')
    db.add(menu)
    row = event(db, guests=70, category='שולחן מתוק')
    row.menu_type = 'SHABBAT'
    db.commit()
    service = EventCalculationService(db)
    def quantity():
        return next(r.quantity for r in service.summarize(row).tool_requirements if r.source_type == 'tablecloths')
    assert quantity() == 11
    MenuService(db).update_template(menu.id, {'name': 'שם חדש'})
    assert quantity() == 11  # renaming the menu does not change its rule
    row.event_category = 'שבת'
    assert quantity() == 11  # the event's category does not control it either
    # User 2026-12-10 (item 10): the menu dialog chooses the calculation type explicitly.
    MenuService(db).update_template(menu.id, {'tablecloth_profile': 'sweet'})
    assert quantity() == 6


@pytest.mark.parametrize('name,profile,total', [('שולחן מתוק','sweet',6), ('שבת','shabbat',21), ('אירוע בשרי','',11), ('שבת','',11), ('שבת','regular',11)])
def test_menu_creation_links_tablecloths_by_its_row_not_by_its_name(db, name, profile, total):
    created = MenuService(db).create_template({'name': name, 'tablecloth_profile': profile})
    assert created['tablecloth_profile'] == (profile or 'regular')  # every menu belongs to a category
    row = event(db, guests=70, category='תיאור בלבד')
    row.menu_type = created['menu_type']
    db.commit()
    service = EventCalculationService(db)
    cloth = next(r for r in service.summarize(row).tool_requirements if r.source_type == 'tablecloths')
    assert cloth.quantity == total  # no calculation settings need to be selected


def _cloths(service, row):
    return next(r for r in service.summarize(row).tool_requirements if r.source_type == 'tablecloths')


@pytest.mark.parametrize('profile,per_table,base', [('regular', 8, 23), ('regular', 10, 18), ('regular', 12, 15), ('sweet', 10, 9), ('shabbat', 10, 36)])
def test_tablecloths_follow_the_guests_at_a_table(db, profile, per_table, base):
    """User 2026-12-30: one number in Settings for the tables, the central tools and the tablecloths."""
    db.add(MenuTemplate(name='תפריט', menu_type='TEST', tablecloth_profile=profile))
    row = event(db, guests=180)
    row.menu_type = 'TEST'
    config = CalculationConfigService(db).get()
    config['tables']['guests_per_table'] = per_table
    CalculationConfigService(db).save(config)
    db.commit()
    service = EventCalculationService(db)
    cloth = _cloths(service, row)
    assert cloth.details['base_quantity'] == base and cloth.quantity == base + ceil(base / 6)


def test_tablecloths_follow_the_tables_typed_in_the_event(db):
    row = event(db, guests=180)
    service = EventCalculationService(db)
    service.update_settings(row.id, EventCalculationSettingsUpdate(quantity_overrides={'tables': 20}))
    assert _cloths(service, row).quantity == 20 + 4


def test_an_event_approved_before_keeps_its_number_of_guests_for_a_cloth():
    config = deepcopy(DEFAULTS)
    config['tables']['guests_per_table'] = 10
    config['tablecloths']['portions_per_cloth'] = {'regular': 8, 'sweet': 16, 'shabbat': 8}
    assert calculate_tablecloths(180, 'regular', config, tables=18)[1] == 23
    assert calculate_tablecloths(180, 'sweet', config)[1] == 12


def test_migration_drops_the_separate_number_and_keeps_none_as_none():
    from pathlib import Path
    spec = importlib.util.spec_from_file_location('cloths_migration', Path(__file__).parents[1] / 'alembic/versions/c5d6e7f8a9b1_tablecloths_follow_the_tables.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    payload = {'tablecloths': {'portions_per_cloth': {'regular': 8, 'row_1': 0}, 'multipliers': {'regular': 1, 'row_1': 1}, 'spare_per': 6}}
    with create_engine('sqlite://').begin() as conn:
        conn.execute(text('CREATE TABLE calculation_config (id INTEGER PRIMARY KEY, payload JSON)'))
        conn.execute(text('INSERT INTO calculation_config VALUES (1, :payload)'), {'payload': json.dumps(payload)})
        with Operations.context(MigrationContext.configure(conn)):
            module.upgrade()
        saved = json.loads(conn.execute(text('SELECT payload FROM calculation_config')).scalar())
    assert saved == {'tablecloths': {'multipliers': {'regular': 1, 'row_1': 0}, 'spare_per': 6}}


def test_migration_classifies_existing_templates_without_rewriting_other_data():
    engine = create_engine('sqlite://')
    from pathlib import Path
    spec = importlib.util.spec_from_file_location('tablecloth_migration', Path(__file__).parents[1] / 'alembic/versions/l5a6b7c8d9e0_menu_tablecloth_profile.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with engine.begin() as conn:
        conn.execute(text('CREATE TABLE menu_templates (id INTEGER PRIMARY KEY, menu_type TEXT, name TEXT, base_price_per_guest FLOAT)'))
        conn.execute(text('INSERT INTO menu_templates VALUES (1, :key, :name, 100), (2, :sweet, :sweet, 55), (3, :regular, :regular, 77)'), {'key': 'SHABBAT', 'name': 'תפריט שבת', 'sweet': 'שולחן מתוק', 'regular': 'אחר'})
        with Operations.context(MigrationContext.configure(conn)):
            module.upgrade()
        assert conn.execute(text('SELECT tablecloth_profile, base_price_per_guest FROM menu_templates ORDER BY id')).all() == [('shabbat', 100), ('sweet', 55), ('regular', 77)]
