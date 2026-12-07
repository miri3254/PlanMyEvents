import { Injectable } from '@angular/core';
import { Observable } from 'rxjs';
import { BaseApiService } from '../core/services/base-api.service';
import { DishServingSet, DishTypeDefault, ServingTemplate } from '../core/models/api.models';

/** Settings → צירופי כלים; a dish links to one instead of listing tools one by one. */
@Injectable({ providedIn: 'root' })
export class ApiServingTemplateService extends BaseApiService {
  list(): Observable<ServingTemplate[]> {
    return this.get<ServingTemplate[]>('/serving-templates');
  }

  save(template: ServingTemplate): Observable<ServingTemplate> {
    return template.id
      ? this.put<ServingTemplate>(`/serving-templates/${template.id}`, template)
      : this.post<ServingTemplate>('/serving-templates', template);
  }

  remove(id: number): Observable<unknown> {
    return this.delete(`/serving-templates/${id}`);
  }

  dishTypes(): Observable<string[]> {
    return this.get<string[]>('/serving-templates/dish-types');
  }

  dishTypeDefaults(): Observable<DishTypeDefault[]> {
    return this.get<DishTypeDefault[]>('/serving-templates/dish-type-defaults');
  }

  saveDishTypeDefaults(rows: DishTypeDefault[]): Observable<DishTypeDefault[]> {
    return this.put<DishTypeDefault[]>('/serving-templates/dish-type-defaults', rows);
  }

  importWorkbook(): Observable<{ templates_created: number; templates_skipped: number; tools_created: number }> {
    return this.post('/serving-templates/import-workbook', {});
  }

  /** Import the workbook combinations, give every untyped dish a type, set the per-type defaults. */
  autofill(): Observable<{ templates_created: number; tools_created: number; by_menu: number; by_name: number;
                           already_set: number; unknown: string[]; defaults_set: string[] }> {
    return this.post('/serving-templates/autofill', {});
  }

  applyToDish(dishId: number, templateId: number): Observable<DishServingSet[]> {
    return this.post<DishServingSet[]>(`/dishes/${dishId}/serving-sets/from-template`, { template_id: templateId });
  }
}
