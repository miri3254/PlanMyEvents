import { Component, OnDestroy, OnInit, inject } from '@angular/core';
import { ExcelImportComponent } from '../../shared/excel-import/excel-import.component';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Subject, EMPTY, forkJoin, of } from 'rxjs';
import { StockCountDraft } from '../../shared/stock-count-draft';
import { ExcelExportService } from '../../services/excel-export.service';
import { catchError, finalize, map, takeUntil } from 'rxjs/operators';
import { LoadingOverlayComponent } from '../../shared/loading-overlay/loading-overlay.component';
import { ServingTemplatesComponent } from '../../shared/serving-templates/serving-templates.component';
import { TableSettingsEditorComponent } from '../../shared/table-settings/table-settings-editor.component';
import { ActivatedRoute, Router } from '@angular/router';
import { Tool } from '../../core/models';
import { ApiToolService } from '../../services/api-tool.service';
import { ApiLookupService } from '../../services/api-lookup.service';
import { ApiSaveCheckService } from '../../services/api-save-check.service';
import { apiErrorMessage } from '../../core/utils/api-error.util';
import { ApiTool, ToolCreate, ToolUpdate, LookupValue } from '../../core/models/api.models';

const FALLBACK_INVENTORY_STATUSES = ['במלאי', 'מלאי נמוך', 'אין במלאי'];
const FALLBACK_TOOL_CATEGORIES = ['צלחות', 'כוסות', 'סכו"ם', 'מפות', 'כלי הגשה'];
const FALLBACK_TOOL_SUB_CATEGORIES = ['אמיתי', 'חד פעמי'];
import { ButtonModule } from 'primeng/button';
import { DialogModule } from 'primeng/dialog';
import { InputTextModule } from 'primeng/inputtext';
import { InputNumberModule } from 'primeng/inputnumber';
import { CardModule } from 'primeng/card';
import { TagModule } from 'primeng/tag';
import { ConfirmDialogModule } from 'primeng/confirmdialog';
import { ToastModule } from 'primeng/toast';
import { ConfirmationService, MessageService } from 'primeng/api';
import { SelectModule } from 'primeng/select';
import { TableModule } from 'primeng/table';
import { SelectButtonModule } from 'primeng/selectbutton';
import { CheckboxModule } from 'primeng/checkbox';
import { DividerModule } from 'primeng/divider';
import { TooltipModule } from 'primeng/tooltip';
import { TextareaModule } from 'primeng/textarea';

@Component({
  selector: 'app-tools',
  standalone: true,
  imports: [
    ExcelImportComponent,
    CommonModule,
    FormsModule,
    ButtonModule,
    DialogModule,
    InputTextModule,
    InputNumberModule,
    CardModule,
    TagModule,
    ConfirmDialogModule,
    ToastModule,
    SelectModule,
    TableModule,
    SelectButtonModule,
    CheckboxModule,
    DividerModule,
    TooltipModule,
    TextareaModule,
    LoadingOverlayComponent,
    ServingTemplatesComponent,
    TableSettingsEditorComponent
  ],
  templateUrl: './tools.html',
  styleUrls: ['./tools.scss'],
  providers: [ConfirmationService, MessageService]
})
export class ToolsComponent implements OnInit, OnDestroy {
  /** Tools hub tabs (user 2026-12-09): one place for everything about tools. ?tab= opens one. */
  readonly tabs = [
    { key: 'inventory', label: 'מלאי', icon: 'pi pi-box', hint: 'כל הכלים והציוד: כמה יש, מינימום, ומחיר אריזה לחד פעמי.' },
    { key: 'templates', label: 'ערכות הגשה', icon: 'pi pi-th-large', hint: 'אילו כלים הולכים יחד להגשת מנה (למשל קערה + כף). במנה בוחרים ערכה.' },
    { key: 'table-setting', label: 'עריכת שולחן לסועד', icon: 'pi pi-users', hint: 'הכלים של כל סועד: עריכה בחד פעמי, עריכה בכלים אמיתיים, וחד פעמי ספייר לתפריט מגשים.' },
    { key: 'defaults', label: 'ברירות מחדל לפי סוג מנה', icon: 'pi pi-sliders-h', hint: 'איזו ערכה מקבלת מנה שלא נבחרה לה ערכה, להגשה אישית ולהגשה מרכזית.' },
  ] as const;
  activeTab: string = 'inventory';

  get currentTabHint(): string {
    return this.tabs.find(t => t.key === this.activeTab)?.hint ?? '';
  }

  selectTab(key: string): void {
    this.activeTab = key;
    this.router.navigate([], { relativeTo: this.route, queryParams: { tab: key === 'inventory' ? null : key }, queryParamsHandling: 'merge', replaceUrl: true });
  }

  tools: Tool[] = [];
  filteredTools: Tool[] = [];
  selectedTools: Tool[] = [];

  private readonly destroy$ = new Subject<void>();
  
  searchValue: string = '';
  filterInventoryStatus: string = '';
  filterCategory: string = '';
  filterSubCategory: string = '';
  toolDialog: boolean = false;
  detailDialog: boolean = false;
  submitted: boolean = false;
  isLoading = true;
  stockCount = new StockCountDraft();
  isSavingStock = false;
  
  sortField: string = '';
  sortOrder: 'asc' | 'desc' | '' = '';
  
  tool!: Tool;
  selectedTool: Tool | null = null;
  
  inventorySummary: Array<{
    value: string;
    label: string;
    count: number;
    severity: 'success' | 'warn' | 'danger' | 'info' | 'secondary' | 'contrast' | undefined;
    icon: string;
    badgeClass: string;
  }> = [];
  
  inventoryStatuses: { label: string; value: string }[] = [];
  categories: { label: string; value: string }[] = [];
  subCategories: { label: string; value: string }[] = [];
  statusOptions = [{ label: 'כל הסטטוסים', value: '' }];
  categoryOptions = [{ label: 'כל הקטגוריות', value: '' }];
  subCategoryOptions = [{ label: 'כל התת-קטגוריות', value: '' }];
  
  clonedTools: { [s: string]: Tool } = {};

  private inventoryStatusValues: string[] = [...FALLBACK_INVENTORY_STATUSES];
  private categoryValues: string[] = [...FALLBACK_TOOL_CATEGORIES];
  private subCategoryValues: string[] = [...FALLBACK_TOOL_SUB_CATEGORIES];

  private readonly saveCheck = inject(ApiSaveCheckService);

  constructor(
    private toolService: ApiToolService,
    private confirmationService: ConfirmationService,
    private messageService: MessageService,
    private lookupService: ApiLookupService,
    private excelExportService: ExcelExportService,
    private route: ActivatedRoute,
    private router: Router
  ) {
    this.tool = this.getEmptyTool();
  }

  ngOnInit(): void {
    this.route.queryParamMap.pipe(takeUntil(this.destroy$)).subscribe(params => {
      const tab = params.get('tab');
      this.activeTab = this.tabs.some(t => t.key === tab) ? tab! : 'inventory';
    });
    this.loadTools();
    this.loadLookupData();
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
  }

  /** After an import of sets: the open tab is built again, so it shows what was saved. */
  reloadTab(): void {
    const tab = this.activeTab;
    this.activeTab = 'inventory';
    this.loadTools();
    setTimeout(() => this.activeTab = tab);
  }

  loadTools(): void {
    this.isLoading = true;
    this.toolService.getTools()
      .pipe(
        takeUntil(this.destroy$),
        map(response => (response.items || []).map(tool => this.mapApiToolToTool(tool))),
        catchError(error => {
          console.error('Error loading tools:', error);
          this.messageService.add({
            severity: 'error',
            summary: 'שגיאה',
            detail: 'טעינת הכלים נכשלה'
          });
          return EMPTY;
        }),
        finalize(() => this.isLoading = false)
      )
      .subscribe(tools => {
        this.tools = tools;
        this.applyFilters();
        this.updateInventorySummary();
      });
  }

  private loadLookupData(): void {
    forkJoin({
      statuses: this.lookupService.getLookupCategory('inventory_statuses')
        .pipe(catchError(() => of<string[]>([]))),
      categories: this.lookupService.getLookupCategory('tool_categories')
        .pipe(catchError(() => of<string[]>([]))),
      subCategories: this.lookupService.getLookupCategory('tool_sub_categories')
        .pipe(catchError(() => of<string[]>([])))
    })
      .pipe(takeUntil(this.destroy$))
      .subscribe(({ statuses, categories, subCategories }) => {
        // Lookup service now returns string arrays directly
        this.inventoryStatusValues = statuses.length > 0 ? statuses : FALLBACK_INVENTORY_STATUSES;
        this.categoryValues = categories.length > 0 ? categories : FALLBACK_TOOL_CATEGORIES;
        this.subCategoryValues = subCategories.length > 0 ? subCategories : FALLBACK_TOOL_SUB_CATEGORIES;

        this.inventoryStatuses = this.inventoryStatusValues.map(value => ({ label: value, value }));
        this.categories = this.categoryValues.map(value => ({ label: value, value }));
        this.subCategories = this.subCategoryValues.map(value => ({ label: value, value }));

        this.statusOptions = [{ label: 'כל הסטטוסים', value: '' }, ...this.inventoryStatuses];
        this.categoryOptions = [{ label: 'כל הקטגוריות', value: '' }, ...this.categories];
        this.subCategoryOptions = [{ label: 'כל התת-קטגוריות', value: '' }, ...this.subCategories];

        if (this.filterInventoryStatus && !this.inventoryStatusValues.includes(this.filterInventoryStatus)) {
          this.filterInventoryStatus = '';
        }

        if (this.filterCategory && !this.categoryValues.includes(this.filterCategory)) {
          this.filterCategory = '';
        }

        if (this.filterSubCategory && !this.subCategoryValues.includes(this.filterSubCategory)) {
          this.filterSubCategory = '';
        }

        if (this.toolDialog) {
          if (this.tool.category && !this.categoryValues.includes(this.tool.category)) {
            this.tool.category = this.categoryValues[0] || '';
          }
          if (this.tool.subCategory && !this.subCategoryValues.includes(this.tool.subCategory)) {
            this.tool.subCategory = this.subCategoryValues[0] || '';
          }
          if (this.tool.inventoryStatus && !this.inventoryStatusValues.includes(this.tool.inventoryStatus)) {
            this.tool.inventoryStatus = this.inventoryStatusValues[0] || FALLBACK_INVENTORY_STATUSES[0];
          }
        }

        this.applyFilters();
        this.updateInventorySummary();
      });
  }

  private mapApiToolToTool(apiTool: ApiTool): Tool {
    return {
      id: apiTool.id,
      name: apiTool.name,
      brand: apiTool.brand || '',
      category: apiTool.category,
      subCategory: apiTool.sub_category || '',
      inventoryStatus: apiTool.inventory_status,
      pricePerUnit: apiTool.price_per_unit ?? 0,
      packageQuantity: apiTool.package_quantity ?? 1,
      packagePrice: apiTool.package_price ?? null,
      description: apiTool.description || '',
      quantityInStock: apiTool.quantity_in_stock ?? 0,
      minStockLevel: apiTool.min_stock_level ?? 0
    };
  }

  private mapToolToCreatePayload(tool: Tool): ToolCreate {
    return {
      name: tool.name.trim(),
      brand: tool.brand?.trim() || null,
      category: tool.category,
      sub_category: tool.subCategory || null,
      quantity_in_stock: tool.quantityInStock,
      min_stock_level: tool.minStockLevel || 0,
      price_per_unit: tool.pricePerUnit,
      package_quantity: Math.max(1, Math.round(tool.packageQuantity || 1)),
      package_price: tool.packagePrice ?? null,
      description: tool.description || null
    };
  }

  private mapToolToUpdatePayload(tool: Tool): ToolUpdate {
    const payload: ToolUpdate = this.mapToolToCreatePayload(tool);
    // An unchanged quantity is not sent: an event may have taken stock while the form was open.
    if (tool.quantityInStock === (this.clonedTools[tool.id!] ?? this.tools.find(t => t.id === tool.id))?.quantityInStock) delete payload.quantity_in_stock;
    return payload;
  }

  applyFilters(): void {
    this.filteredTools = this.tools.filter(tool => {
      const matchesSearch = !this.searchValue || 
        tool.name.toLowerCase().includes(this.searchValue.toLowerCase()) ||
        (tool.brand?.toLowerCase().includes(this.searchValue.toLowerCase())) ||
        (tool.description?.toLowerCase().includes(this.searchValue.toLowerCase()));
      
      const matchesStatus = !this.filterInventoryStatus || 
        tool.inventoryStatus === this.filterInventoryStatus;
      
      const matchesCategory = !this.filterCategory || 
        tool.category === this.filterCategory;
      
      const matchesSubCategory = !this.filterSubCategory || 
        tool.subCategory === this.filterSubCategory;
      
      return matchesSearch && matchesStatus && matchesCategory && matchesSubCategory;
    });

    if (this.sortField && this.sortOrder) {
      this.filteredTools.sort((a, b) => {
        let aValue = (a as any)[this.sortField];
        let bValue = (b as any)[this.sortField];

        if (typeof aValue === 'string') {
          aValue = aValue.toLowerCase();
          bValue = bValue.toLowerCase();
        }

        let result = 0;
        if (aValue < bValue) {
          result = -1;
        } else if (aValue > bValue) {
          result = 1;
        }

        return this.sortOrder === 'asc' ? result : -result;
      });
    } else {
      this.filteredTools.sort((a, b) => {
        const aId = a.id || 0;
        const bId = b.id || 0;
        return bId - aId;
      });
    }
  }

  onSearch(): void {
    this.applyFilters();
  }

  clearSearch(): void {
    this.searchValue = '';
    this.applyFilters();
  }

  filterByInventoryStatus(status: string): void {
    this.filterInventoryStatus = status;
    this.applyFilters();
  }

  filterByCategoryValue(category: string): void {
    this.filterCategory = category;
    this.applyFilters();
  }

  filterBySubCategoryValue(subCategory: string): void {
    this.filterSubCategory = subCategory;
    this.applyFilters();
  }

  filterBySubCategory(subCategory: string): void {
    // Toggle - if already selected, clear it
    if (this.filterSubCategory === subCategory) {
      this.filterSubCategory = '';
    } else {
      this.filterSubCategory = subCategory;
    }
    this.applyFilters();
  }

  clearFilters(): void {
    this.searchValue = '';
    this.filterInventoryStatus = '';
    this.filterCategory = '';
    this.filterSubCategory = '';
    this.applyFilters();
  }

  openNew(): void {
    this.tool = this.getEmptyTool();
    this.submitted = false;
    this.toolDialog = true;
  }

  editTool(tool: Tool): void {
    this.tool = { ...tool };
    this.mergeTargetId = null;
    this.toolDialog = true;
  }

  mergeTargetId: number | null = null;
  merging = false;

  /** Tools this one can be merged into: same kind (disposable with disposable, real with real). */
  mergeOptions(): { label: string; value: number }[] {
    const current = this.tool;
    return this.tools
      .filter(t => t.id !== current.id && (!current.subCategory || !t.subCategory || t.subCategory === current.subCategory))
      .map(t => ({ label: `${t.name}${t.quantityInStock ? ` (במלאי ${t.quantityInStock})` : ''}`, value: t.id }));
  }

  mergeTool(): void {
    const source = this.tool;
    const target = this.tools.find(t => t.id === this.mergeTargetId);
    if (!source?.id || !target) return;
    this.confirmationService.confirm({
      message: `"${source.name}" יאוחד לתוך "${target.name}": המלאי יתחבר, וכל הערכות, עריכות השולחן והאירועים יעברו ל"${target.name}". "${source.name}" יימחק מהרשימה.`,
      header: 'איחוד כלים',
      icon: 'pi pi-clone',
      acceptLabel: 'איחוד',
      rejectLabel: 'ביטול',
      accept: () => {
        this.merging = true;
        this.toolService.mergeTool(source.id, target.id).pipe(takeUntil(this.destroy$), finalize(() => this.merging = false)).subscribe({
          next: result => {
            this.messageService.add({ severity: 'success', summary: 'הכלים אוחדו', detail: result.message, life: 4000 });
            this.toolDialog = false;
            this.loadTools();
          },
          error: err => this.messageService.add({ severity: 'error', summary: 'האיחוד נכשל',
            detail: typeof err?.error?.detail === 'string' ? err.error.detail : (err?.error?.message || ''), life: 5000 }),
        });
      }
    });
  }

  viewToolDetails(tool: Tool): void {
    this.selectedTool = { ...tool };
    this.detailDialog = true;
  }

  editFromDetails(): void {
    if (this.selectedTool) {
      this.tool = { ...this.selectedTool };
      this.detailDialog = false;
      this.toolDialog = true;
    }
  }

  deleteTool(tool: Tool): void {
    this.confirmationService.confirm({
      message: `למחוק את ${tool.name}?`,
      header: 'אישור מחיקה',
      icon: 'pi pi-exclamation-triangle',
      acceptLabel: 'מחק',
      rejectLabel: 'ביטול',
      acceptButtonStyleClass: 'p-button-danger',
      accept: () => {
        this.toolService.deleteTool(tool.id)
          .pipe(
            takeUntil(this.destroy$),
            catchError(error => {
              console.error('Error deleting tool:', error);
              this.messageService.add({
                severity: 'error',
                summary: 'שגיאה',
                detail: typeof error?.error?.detail === 'string' ? error.error.detail : 'מחיקת הכלי נכשלה',
                life: 9000
              });
              return EMPTY;
            })
          )
          .subscribe(() => {
            this.messageService.add({
              severity: 'success',
              summary: 'הצלחה',
              detail: 'הכלי נמחק בהצלחה',
              life: 3000
            });
            this.loadTools();
          });
      }
    });
  }

  deleteSelectedTools(): void {
    if (!this.selectedTools.length) {
      return;
    }

    this.confirmationService.confirm({
      message: `למחוק ${this.selectedTools.length} כלים?`,
      header: 'אישור מחיקה',
      icon: 'pi pi-exclamation-triangle',
      acceptLabel: 'מחק',
      rejectLabel: 'ביטול',
      acceptButtonStyleClass: 'p-button-danger',
      accept: () => {
        const ids = this.selectedTools.map(tool => tool.id);
        
        if (ids.length > 1) {
          this.toolService.deleteMultipleTools(ids)
            .pipe(
              takeUntil(this.destroy$),
              catchError(error => {
                console.error('Error deleting tools:', error);
                this.messageService.add({
                  severity: 'error',
                  summary: 'שגיאה',
                  detail: typeof error?.error?.detail === 'string' ? error.error.detail : 'מחיקת הכלים נכשלה',
                  life: 9000
                });
                return EMPTY;
              })
            )
            .subscribe(result => {
              this.selectedTools = [];
              // Tools in use stay: the server says which ones (item 11).
              const partial = (result?.deleted_count ?? ids.length) < ids.length;
              this.messageService.add(partial
                ? { severity: 'warn', summary: 'חלק מהכלים לא נמחקו', detail: result.message, life: 9000 }
                : { severity: 'success', summary: 'הצלחה', detail: 'הכלים נמחקו בהצלחה', life: 3000 });
              this.loadTools();
            });
        } else {
          this.toolService.deleteTool(ids[0])
            .pipe(
              takeUntil(this.destroy$),
              catchError(error => {
                console.error('Error deleting tool:', error);
                this.messageService.add({
                  severity: 'error',
                  summary: 'שגיאה',
                  detail: typeof error?.error?.detail === 'string' ? error.error.detail : 'מחיקת הכלי נכשלה',
                  life: 9000
                });
                return EMPTY;
              })
            )
            .subscribe(() => {
              this.selectedTools = [];
              this.messageService.add({
                severity: 'success',
                summary: 'הצלחה',
                detail: 'הכלי נמחק בהצלחה',
                life: 3000
              });
              this.loadTools();
            });
        }
      }
    });
  }

  hideDialog(): void {
    this.toolDialog = false;
    this.submitted = false;
  }

  hideDetailDialog(): void {
    this.detailDialog = false;
    this.selectedTool = null;
  }

  saveTool(): void {
    this.submitted = true;

    if (!this.tool.name?.trim()) {
      this.messageService.add({ severity: 'warn', summary: 'חסר מידע', detail: 'יש למלא שם כלי' });
      return;
    }

    // איפוס מחיר לכלים שאינם חד פעמי
    if (!this.isDisposableTool(this.tool)) {
      // Real dishware is charged to the client per guest (menu), not costed per unit.
      this.tool.pricePerUnit = 0;
      this.tool.packagePrice = null;
      this.tool.packageQuantity = 1;
    }

    const isUpdate = !!this.tool.id;
    const payload = isUpdate
      ? this.mapToolToUpdatePayload(this.tool)
      : this.mapToolToCreatePayload(this.tool);

    this.saveCheck.confirmThen(this.confirmationService, [{
      kind: 'tool', item_id: this.tool.id, name: this.tool.name, stock: payload.quantity_in_stock, sub_category: this.tool.subCategory
    }], () => this.sendTool(payload));
  }

  private sendTool(payload: ToolCreate | ToolUpdate): void {
    const isUpdate = !!this.tool.id;
    const request$ = isUpdate
      ? this.toolService.updateTool(this.tool.id, payload as ToolUpdate)
      : this.toolService.createTool(payload as ToolCreate);

    request$
      .pipe(
        takeUntil(this.destroy$),
        catchError(error => {
          console.error('Error saving tool:', error);
          this.messageService.add({
            severity: 'error',
            summary: 'שגיאה',
            detail: apiErrorMessage(error, 'שמירת הכלי נכשלה'),
            life: 7000
          });
          return EMPTY;
        })
      )
      .subscribe(() => {
        this.messageService.add({
          severity: 'success',
          summary: 'הצלחה',
          detail: isUpdate ? 'הכלי עודכן בהצלחה' : 'הכלי נוצר בהצלחה',
          life: 3000
        });
        this.toolDialog = false;
        this.tool = this.getEmptyTool();
        this.loadTools();
      });
  }

  sortBy(field: string): void {
    if (this.sortField === field) {
      if (this.sortOrder === 'asc') {
        this.sortOrder = 'desc';
      } else if (this.sortOrder === 'desc') {
        this.sortOrder = '';
        this.sortField = '';
      } else {
        this.sortOrder = 'asc';
      }
    } else {
      this.sortField = field;
      this.sortOrder = 'asc';
    }
    
    this.applyFilters();
  }

  getSortIcon(field: string): string {
    if (this.sortField !== field) {
      return 'pi pi-sort-alt';
    }
    return this.sortOrder === 'asc' ? 'pi pi-sort-amount-up' : 'pi pi-sort-amount-down';
  }

  onSelectAllChange(event: any): void {
    if (event.checked) {
      this.selectedTools = [...this.filteredTools];
    } else {
      this.selectedTools = [];
    }
  }

  // ========================================
  // Stock count mode (edit the whole stock column, save changed rows)
  // ========================================

  startStockCount(): void {
    this.stockCount.start(this.tools);
  }

  cancelStockCount(): void {
    if (this.stockCount.changes().length === 0) {
      this.stockCount.reset();
      return;
    }
    this.confirmationService.confirm({
      message: 'יש שינויים שלא נשמרו. לבטל אותם?',
      header: 'ביטול ספירת מלאי',
      icon: 'pi pi-exclamation-triangle',
      acceptLabel: 'כן, לבטל',
      rejectLabel: 'המשך ספירה',
      accept: () => this.stockCount.reset()
    });
  }

  saveStockCount(): void {
    const changes = this.stockCount.changes();
    if (changes.length === 0) {
      this.stockCount.reset();
      return;
    }
    this.saveCheck.confirmThen(this.confirmationService,
      changes.map(change => ({ kind: 'tool' as const, item_id: change.id, stock: change.quantity })),
      () => this.sendStockCount(changes));
  }

  private sendStockCount(changes: { id: number; quantity: number }[]): void {
    this.isSavingStock = true;
    forkJoin(changes.map(change =>
      this.toolService.updateTool(change.id, { quantity_in_stock: change.quantity }).pipe(
        map(() => true),
        catchError(error => {
          console.error('Error updating stock:', error);
          return of(false);
        })
      )
    ))
      .pipe(takeUntil(this.destroy$), finalize(() => this.isSavingStock = false))
      .subscribe(results => {
        const failed = results.filter(ok => !ok).length;
        const saved = results.length - failed;
        if (saved > 0) {
          this.messageService.add({ severity: 'success', summary: 'המלאי עודכן', detail: `עודכנו ${saved} כלים`, life: 3000 });
        }
        if (failed > 0) {
          this.messageService.add({ severity: 'error', summary: 'שגיאה', detail: `עדכון ${failed} כלים נכשל`, life: 5000 });
        }
        this.stockCount.reset();
        this.loadTools();
      });
  }

  onRowEditInit(tool: Tool): void {
    this.clonedTools[tool.id] = { ...tool };
  }

  onRowEditSave(tool: Tool): void {
    const payload = this.mapToolToUpdatePayload(tool);
    this.saveCheck.confirmThen(this.confirmationService, [{
      kind: 'tool', item_id: tool.id, name: tool.name, stock: payload.quantity_in_stock, sub_category: tool.subCategory
    }], () => this.sendToolRow(tool, payload), () => {
      const idx = this.filteredTools.findIndex(item => item.id === tool.id);
      if (idx > -1) this.onRowEditCancel(tool, idx);
    });
  }

  private sendToolRow(tool: Tool, payload: ToolUpdate): void {
    delete this.clonedTools[tool.id];
    this.toolService.updateTool(tool.id, payload)
      .pipe(
        takeUntil(this.destroy$),
        catchError(error => {
          console.error('Error updating tool:', error);
          this.messageService.add({
            severity: 'error',
            summary: 'שגיאה',
            detail: apiErrorMessage(error, 'עדכון הכלי נכשל'),
            life: 7000
          });
          return EMPTY;
        })
      )
      .subscribe(() => {
        this.messageService.add({
          severity: 'success',
          summary: 'הצלחה',
          detail: 'הכלי עודכן בהצלחה',
          life: 3000
        });
        this.loadTools();
      });
  }

  onRowEditCancel(tool: Tool, index: number): void {
    this.filteredTools[index] = this.clonedTools[tool.id];
    delete this.clonedTools[tool.id];
  }

  getStatusSeverity(status: string | undefined): 'success' | 'warn' | 'danger' | 'info' | 'secondary' | 'contrast' | undefined {
    if (!status) return 'info';
    const normalized = status.toLowerCase();
    if (normalized.includes('אזל') || normalized.includes('חסר') || normalized.includes('empty') || normalized.includes('out')) {
      return 'danger';
    }
    if (normalized.includes('נמוך') || normalized.includes('קריטי') || normalized.includes('low')) {
      return 'warn';
    }
    if (normalized.includes('במלאי') || normalized.includes('available') || normalized.includes('stock')) {
      return 'success';
    }
    return 'info';
  }

  getStatusIcon(status: string | undefined): string {
    if (!status) return 'pi pi-info-circle';
    const normalized = status.toLowerCase();
    if (normalized.includes('אזל') || normalized.includes('חסר') || normalized.includes('empty') || normalized.includes('out')) {
      return 'pi pi-times-circle';
    }
    if (normalized.includes('נמוך') || normalized.includes('קריטי') || normalized.includes('low')) {
      return 'pi pi-exclamation-circle';
    }
    if (normalized.includes('במלאי') || normalized.includes('available') || normalized.includes('stock')) {
      return 'pi pi-check-circle';
    }
    return 'pi pi-info-circle';
  }

  getSubCategorySeverity(subCategory: string | undefined): 'success' | 'warn' | 'danger' | 'info' | 'secondary' | 'contrast' | undefined {
    if (!subCategory) return 'info';
    if (subCategory === 'חד״פ') {
      return 'info';
    }
    if (subCategory === 'אמיתי') {
      return 'success';
    }
    return 'secondary';
  }

  trackByTool(index: number, tool: Tool): number {
    return tool.id;
  }

  getComputedInventoryStatus(tool: Tool): string {
    const qty = tool.quantityInStock ?? 0;
    const minLevel = tool.minStockLevel ?? 0;
    if (qty <= 0) {
      return 'אזל';
    }
    if (qty <= minLevel) {
      return 'מלאי נמוך';
    }
    return 'במלאי';
  }

  private getEmptyTool(): Tool {
    const defaultCategory = this.categoryValues[0] || '';
    const defaultSubCategory = this.subCategoryValues[0] || '';

    return {
      id: 0,
      name: '',
      inventoryStatus: 'במלאי',
      brand: '',
      pricePerUnit: 0,
      packageQuantity: 1,
      packagePrice: null,
      category: defaultCategory,
      subCategory: defaultSubCategory,
      description: '',
      quantityInStock: 0,
      minStockLevel: 0
    };
  }

  private updateInventorySummary(): void {
    // Build summary from actual tool statuses, not from lookup values
    const statusCounts = new Map<string, number>();
    
    this.tools.forEach(tool => {
      const status = tool.inventoryStatus || 'לא מוגדר';
      statusCounts.set(status, (statusCounts.get(status) || 0) + 1);
    });

    this.inventorySummary = Array.from(statusCounts.entries()).map(([status, count]) => {
      const severity = this.getStatusSeverity(status);
      return {
        value: status,
        label: status,
        count,
        severity,
        icon: this.getStatusIcon(status),
        badgeClass: this.getFilterBadgeClass(severity)
      };
    });
    
    // Sort by severity: danger first, then warn, then success
    const severityOrder = { danger: 0, warn: 1, success: 2, info: 3, secondary: 4, contrast: 5 };
    this.inventorySummary.sort((a, b) => {
      const orderA = severityOrder[a.severity || 'info'] ?? 6;
      const orderB = severityOrder[b.severity || 'info'] ?? 6;
      return orderA - orderB;
    });
  }
  /** Display only: the backend stores package price / units as the unit price. */
  unitPriceOf(tool: Tool): number {
    if (tool.packagePrice == null) return tool.pricePerUnit ?? 0;
    return tool.packagePrice / Math.max(1, tool.packageQuantity || 1);
  }

  isDisposableTool(tool: Tool): boolean {
    return tool.subCategory === 'חד פעמי';
  }

  exportShortages(): void {
    const isShortage = (t: Tool) =>
      (t.minStockLevel ?? 0) > 0 && (t.quantityInStock ?? 0) < (t.minStockLevel ?? 0);

    const headers = ['שם הכלי', 'קטגוריה', 'סוג', 'כמות במלאי', 'כמות מינימום'];

    const disposableShortages = this.tools
      .filter(t => t.subCategory === 'חד פעמי' && isShortage(t))
      .map(t => [t.name, t.category, t.subCategory ?? '', t.quantityInStock ?? 0, t.minStockLevel ?? 0]);

    const realToolShortages = this.tools
      .filter(t => t.subCategory !== 'חד פעמי' && isShortage(t))
      .map(t => [t.name, t.category, t.subCategory ?? '', t.quantityInStock ?? 0, t.minStockLevel ?? 0]);

    this.excelExportService.exportSheets(
      [
        { name: 'חוסרי כלים אמיתיים', headers, rows: realToolShortages },
        { name: 'חוסרי חד פעמי',      headers, rows: disposableShortages }
      ],
      `חוסרי_כלים_${this.excelExportService.todayString()}.xlsx`
    );

    const total = disposableShortages.length + realToolShortages.length;
    this.messageService.add({
      severity: total > 0 ? 'success' : 'info',
      summary: total > 0 ? 'יצוא הצליח' : 'אין חוסרים',
      detail: total > 0
        ? `הקובץ הורד בהצלחה (${realToolShortages.length} כלים אמיתיים, ${disposableShortages.length} חד פעמי)`
        : 'לא נמצאו כלים החורגים מרמת המינימום',
      life: 4000
    });
  }

  private getFilterBadgeClass(
    severity: 'success' | 'warn' | 'danger' | 'info' | 'secondary' | 'contrast' | undefined
  ): string {
    switch (severity) {
      case 'success':
        return 'filter-stat-success';
      case 'warn':
        return 'filter-stat-warning';
      case 'danger':
        return 'filter-stat-danger';
      default:
        return 'filter-stat-neutral';
    }
  }
  
}
