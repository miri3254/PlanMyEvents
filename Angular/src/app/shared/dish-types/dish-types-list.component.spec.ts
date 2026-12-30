import { TestBed } from '@angular/core/testing';
import { Subject, of, throwError } from 'rxjs';
import { MessageService } from 'primeng/api';
import { ApiLookupService } from '../../services/api-lookup.service';
import { DishTypesListComponent } from './dish-types-list.component';

describe('DishTypesListComponent', () => {
  const api = jasmine.createSpyObj('ApiLookupService', ['getAllLookupData', 'addLookupValue', 'updateLookupValue', 'deleteLookupValue']);
  const messages = { add: jasmine.createSpy('add') };
  const tick = () => new Promise(resolve => setTimeout(resolve));
  let component: DishTypesListComponent;

  beforeEach(() => {
    Object.values(api).forEach((spy: any) => spy.calls.reset());
    messages.add.calls.reset();
    api.getAllLookupData.and.returnValue(of({ dish_types: ['סלט', 'מרק'] }));
    TestBed.configureTestingModule({ imports: [DishTypesListComponent],
      providers: [{ provide: ApiLookupService, useValue: api }, { provide: MessageService, useValue: messages }] });
    component = TestBed.createComponent(DishTypesListComponent).componentInstance;
    component.ngOnInit();
  });

  it('adds a type and tells the screen to read the kits again', async () => {
    const changed = jasmine.createSpy();
    component.changed.subscribe(changed);
    api.addLookupValue.and.returnValue(of({}));
    component.newType = ' קינוח ';
    component.add();
    await tick();
    expect(api.addLookupValue).toHaveBeenCalledWith('dish_types', 'קינוח');
    expect(component.newType).toBe('');
    expect(changed).toHaveBeenCalledTimes(1);
  });

  it('saves an edited row before deleting it', async () => {
    const saved = new Subject();
    api.updateLookupValue.and.returnValue(saved);
    api.deleteLookupValue.and.returnValue(of({}));
    component.types[0] = 'סלטים';
    component.update(0);
    component.remove(0);
    await tick();
    expect(api.deleteLookupValue).not.toHaveBeenCalled();
    saved.next({}); saved.complete();
    await tick();
    expect(api.deleteLookupValue).toHaveBeenCalledWith('dish_types', 0);
  });

  it('says why a type was not deleted', async () => {
    api.deleteLookupValue.and.returnValue(throwError(() => ({ error: { detail: 'יש 3 מנות' } })));
    component.remove(1);
    await tick();
    expect(messages.add.calls.mostRecent().args[0].detail).toBe('יש 3 מנות');
    expect(component.types).toEqual(['סלט', 'מרק']);
  });
});
