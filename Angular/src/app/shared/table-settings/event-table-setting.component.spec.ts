import { ComponentFixture, TestBed } from '@angular/core/testing';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { provideRouter } from '@angular/router';
import { of } from 'rxjs';
import { EventTableSetting, EventTableSettingView } from '../../core/models/api.models';
import { ApiTableSettingService } from '../../services/api-table-setting.service';
import { EventTableSettingComponent } from './event-table-setting.component';

describe('EventTableSettingComponent', () => {
  let fixture: ComponentFixture<EventTableSettingComponent>;
  let component: EventTableSettingComponent;
  let choices: (EventTableSetting | null)[];
  const plate = { name: 'צלחת', tool_id: 8, quantity: 2, quantity_basis: 'place_setting' as const };
  const view = (extra: Partial<EventTableSettingView> = {}): EventTableSettingView => ({
    group: 'disposable', source: 'profile', name: 'מתוק', menu_name: 'מתוק', edited: false, kind_id: 5, items: [plate], ...extra });

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [EventTableSettingComponent, NoopAnimationsModule],
      providers: [provideRouter([]), { provide: ApiTableSettingService, useValue: { list: () => of([
        { id: 5, name: 'מתוק', group: 'disposable' }, { id: 6, name: 'חגיגי', group: 'disposable' }, { id: 7, name: 'אמיתי', group: 'real' }]) } }],
    });
    fixture = TestBed.createComponent(EventTableSettingComponent);
    component = fixture.componentInstance;
    choices = [];
    component.choice.subscribe(choice => choices.push(choice));
    fixture.componentRef.setInput('view', view());
    fixture.detectChanges();
  });

  it('shows the set of the menu and offers only sets of the same kind of dishware', () => {
    expect(fixture.nativeElement.textContent).toContain('2 צלחת');
    expect(fixture.nativeElement.textContent).toContain('ברירת המחדל לסוג התפריט');
    expect(component.options.map(option => option.value)).toEqual([null, 5, 6]);
    component.choose(6);
    expect(choices).toEqual([{ group: 'disposable', kind_id: 6 }]);
  });

  it('edits a copy for this event only, and goes back to the menu', () => {
    component.edit();
    component.draft![0].quantity = 3;
    component.draft!.push({ name: '', tool_id: null, quantity: 1, quantity_basis: 'place_setting' });
    expect(plate.quantity).toBe(2);
    component.saveRows();
    expect(choices.pop()).toEqual({ group: 'disposable', items: [{ ...plate, quantity: 3 }] });
    fixture.componentRef.setInput('view', view({ source: 'event', edited: true, kind_id: null, items: [{ ...plate, quantity: 3 }] }));
    fixture.detectChanges();
    expect(component.draft).toBeNull();
    expect(component.chosen).toBe(-1);
    component.choose(null);
    expect(choices.pop()).toBeNull();
  });
});
