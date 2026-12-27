import { Injectable } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable, EMPTY, expand, map, reduce } from 'rxjs';
import { ApiResponse } from '../models/api.models';
import { environment } from '../../../environments/environment';

@Injectable({
  providedIn: 'root'
})
export class BaseApiService {
  protected baseUrl = environment.apiUrl;

  constructor(protected http: HttpClient) {}

  protected buildParams(params: { [key: string]: any }): HttpParams {
    let httpParams = new HttpParams();
    
    Object.keys(params).forEach(key => {
      const value = params[key];
      if (value !== null && value !== undefined && value !== '') {
        if (Array.isArray(value)) {
          value.forEach(item => {
            httpParams = httpParams.append(key, item.toString());
          });
        } else {
          httpParams = httpParams.set(key, value.toString());
        }
      }
    });
    
    return httpParams;
  }

  protected get<T>(endpoint: string, params?: { [key: string]: any }): Observable<T> {
    const url = `${this.baseUrl}${endpoint}`;
    const httpParams = params ? this.buildParams(params) : undefined;
    
    return this.http.get<T>(url, { params: httpParams });
  }

  /** A list screen needs every row: the server sends at most 200 at a time, so the pages are joined.
   *  A caller that asks for its own `skip`, or for fewer rows than a page, gets only what it asked for. */
  protected getAllPages<T>(endpoint: string, params: { [key: string]: any } = {}): Observable<ApiResponse<T>> {
    if (params['skip'] || (params['limit'] && params['limit'] < 200)) {
      return this.get<ApiResponse<T>>(endpoint, params);
    }
    const page = (skip: number) => this.get<ApiResponse<T>>(endpoint, { ...params, limit: 200, skip });
    return page(0).pipe(
      expand(p => p.items.length > 0 && p.skip + p.items.length < p.total ? page(p.skip + p.items.length) : EMPTY),
      reduce((all: ApiResponse<T> | null, p) => all ? { ...all, items: [...all.items, ...p.items] } : p, null),
      map(all => all as ApiResponse<T>)
    );
  }

  protected post<T>(endpoint: string, body: any): Observable<T> {
    const url = `${this.baseUrl}${endpoint}`;
    return this.http.post<T>(url, body);
  }

  protected put<T>(endpoint: string, body: any): Observable<T> {
    const url = `${this.baseUrl}${endpoint}`;
    return this.http.put<T>(url, body);
  }

  protected patch<T>(endpoint: string, body: any): Observable<T> {
    const url = `${this.baseUrl}${endpoint}`;
    return this.http.patch<T>(url, body);
  }

  protected delete<T>(endpoint: string): Observable<T> {
    const url = `${this.baseUrl}${endpoint}`;
    return this.http.delete<T>(url);
  }
}