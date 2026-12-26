import { Injectable } from '@angular/core';
import { Observable, EMPTY, expand, reduce, map } from 'rxjs';
import { BaseApiService } from '../core/services/base-api.service';
import { 
  ApiProduct, 
  ProductCreate, 
  ProductUpdate,
  ProductsQueryParams,
  ApiResponse
} from '../core/models/api.models';

@Injectable({
  providedIn: 'root'
})
export class ApiProductService extends BaseApiService {

  // Products CRUD
  // limit >= 200 without skip means "everything": the API caps a page at 200,
  // so follow the pages and return one combined response.
  getProducts(params?: ProductsQueryParams): Observable<ApiResponse<ApiProduct>> {
    const limit = Number((params as any)?.limit ?? 0);
    if (limit < 200 || (params as any)?.skip) {
      return this.get<ApiResponse<ApiProduct>>('/products', params);
    }
    const page = (skip: number) => this.get<ApiResponse<ApiProduct>>('/products', { ...(params as any), limit: 200, skip });
    return page(0).pipe(
      expand(p => p.skip + p.items.length < p.total && p.items.length > 0 ? page(p.skip + p.items.length) : EMPTY),
      reduce((acc: ApiResponse<ApiProduct> | null, p) => acc ? { ...acc, items: [...acc.items, ...p.items], limit: acc.items.length + p.items.length } : p, null),
      map(r => r as ApiResponse<ApiProduct>)
    );
  }

  getProduct(productId: number): Observable<ApiProduct> {
    return this.get<ApiProduct>(`/products/${productId}`);
  }

  createProduct(product: ProductCreate): Observable<ApiProduct> {
    return this.post<ApiProduct>('/products', product);
  }

  updateProduct(productId: number, product: ProductUpdate): Observable<ApiProduct> {
    return this.put<ApiProduct>(`/products/${productId}`, product);
  }

  deleteProduct(productId: number): Observable<void> {
    return this.delete<void>(`/products/${productId}`);
  }

  // Bulk Operations
  createMultipleProducts(products: ProductCreate[]): Observable<{ message: string; success: boolean; count: number }> {
    return this.post<{ message: string; success: boolean; count: number }>('/products/bulk', products);
  }

  deleteMultipleProducts(productIds: number[]): Observable<{ message: string; deleted_count: number; success: boolean }> {
    return this.delete<{ message: string; deleted_count: number; success: boolean }>(`/products/bulk?ids=${productIds.join(',')}`);
  }
}
