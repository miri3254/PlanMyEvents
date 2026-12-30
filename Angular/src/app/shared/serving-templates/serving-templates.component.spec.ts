import { TestBed } from '@angular/core/testing';
import { of } from 'rxjs';
import { MessageService } from 'primeng/api';
import { ServingTemplatesComponent } from './serving-templates.component';
import { TableSettingRowsComponent, toolOptionsFor } from '../table-settings/table-setting-rows.component';
import { ApiServingTemplateService } from '../../services/api-serving-template.service';
import { ApiToolService } from '../../services/api-tool.service';

describe('ServingTemplatesComponent', () => {
  const api = jasmine.createSpyObj('ApiServingTemplateService', ['list', 'dishTypeDefaults', 'save', 'remove', 'saveDishTypeDefaults']);
  const tools = [{ id: 1, name: 'קערה גלאס', sub_category: 'חד פעמי' }, { id: 2, name: 'קערה לכרוב', sub_category: 'אמיתי' }] as any[];

  beforeEach(() => {
    api.list.and.returnValue(of([]));
    api.dishTypeDefaults.and.returnValue(of([{ dish_type: 'סלט', personal_template_id: null, central_template_id: null }]));
    api.save.and.callFake((t: any) => of({ ...t, id: 9 }));
    TestBed.configureTestingModule({
      imports: [ServingTemplatesComponent],
      providers: [
        { provide: ApiServingTemplateService, useValue: api },
        { provide: ApiToolService, useValue: { getAllTools: () => of(tools) } },
        MessageService,
      ],
    });
  });

  it('offers the tools of each dishware kind for the searchable picker', () => {
    expect(toolOptionsFor(tools, 'real').map(o => o.value)).toEqual([2]);
    expect(toolOptionsFor(tools, 'disposable').map(o => o.value)).toEqual([1]);
  });

  it('saves a new combination with only the chosen tools', () => {
    const fixture = TestBed.createComponent(ServingTemplatesComponent);
    fixture.detectChanges();
    const c = fixture.componentInstance;
    c.addTemplate();
    const t = c.templates[0];
    t.name = 'כרוב';
    t.items[0].tool_id = 1;  // disposable row chosen, real row left empty
    c.saveTemplate(t);
    const sent = api.save.calls.mostRecent().args[0];
    expect(sent.items.length).toBe(1);
    expect(sent.items[0].quantity_basis).toBe('auto');
    expect(c.templates[0].id).toBe(9);
  });

  it('shows "auto" as what it means and keeps an automatic row automatic', () => {
    const rows = TestBed.createComponent(TableSettingRowsComponent).componentInstance;
    const item = { tool_id: 1, quantity: 1, quantity_basis: 'auto' as any };
    rows.items = [item];
    rows.mode = 'central';
    expect(rows.basisOf(item)).toBe('serving_group');
    rows.pickBasis(item, 'place_setting');
    expect(item.quantity_basis).toBe('place_setting');
    rows.pickBasis(item, 'serving_group');
    expect(item.quantity_basis).toBe('auto');
    rows.mode = 'personal';
    expect(rows.basisOf(item)).toBe('place_setting');
  });

  it('keeps a changed quantity in the kit and shows it in the closed row', () => {
    const c = TestBed.createComponent(ServingTemplatesComponent).componentInstance;
    c.tools = tools;
    const t = { id: 3, name: 'כרוב', serving_mode: 'central', items: [{ tool_id: 1, dishware_type: 'disposable', quantity: 1, quantity_basis: 'auto' }] } as any;
    c.itemsOf(t, 'disposable')[0].quantity = 2;
    c.itemsOf(t, 'real').push({ tool_id: 2, quantity: 1, quantity_basis: 'auto' } as any);
    c.rowsChanged(t);
    expect(t.items.map((i: any) => [i.dishware_type, i.quantity])).toEqual([['disposable', 2], ['real', 1]]);
    expect(c.toolSummary(t, 'disposable')).toBe('2 קערה גלאס');
    c.ngOnDestroy();
  });
});
