import { TestBed } from '@angular/core/testing';
import { of } from 'rxjs';
import { MessageService } from 'primeng/api';
import { ServingTemplatesComponent, toolOptionsFor } from './serving-templates.component';
import { ApiServingTemplateService } from '../../services/api-serving-template.service';
import { ApiToolService } from '../../services/api-tool.service';

describe('ServingTemplatesComponent', () => {
  const api = jasmine.createSpyObj('ApiServingTemplateService', ['list', 'dishTypeDefaults', 'save', 'remove', 'saveDishTypeDefaults', 'importWorkbook']);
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
});
