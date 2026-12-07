import {
  AfterViewInit, ChangeDetectionStrategy, Component, ElementRef, EventEmitter, Input, OnChanges, Output, SimpleChanges, ViewChild
} from '@angular/core';
import { CommonModule } from '@angular/common';
import { TooltipModule } from 'primeng/tooltip';

/**
 * Collapsible block of caterer-editable instruction text (user 2026-11-30).
 * Click the header to open; small toolbar: bold, underline, strike, highlight, numbered/bullet list,
 * clear formatting. No external editor library (works offline). Output is a small HTML subset that
 * the server sanitizes again (FastAPI app/utils/rich_text.py) and prints on the driver sheets.
 */
@Component({
  selector: 'app-instruction-text',
  standalone: true,
  imports: [CommonModule, TooltipModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="instruction-text" [class.open]="open">
      <button type="button" class="it-header" (click)="toggle()" [attr.aria-expanded]="open">
        <i class="pi" [ngClass]="open ? 'pi-chevron-down' : 'pi-chevron-left'"></i>
        <span class="it-title">{{ title }}</span>
        <span class="it-badge" *ngIf="customLabel">{{ customLabel }}</span>
        <span class="it-preview" *ngIf="!open">{{ preview }}</span>
      </button>
      <div class="it-body" [hidden]="!open">
        <div class="it-toolbar" (mousedown)="$event.preventDefault()">
          <button type="button" (click)="exec('bold')" pTooltip="הדגשה"><b>B</b></button>
          <button type="button" (click)="exec('underline')" pTooltip="קו תחתון"><u>U</u></button>
          <button type="button" (click)="exec('strikeThrough')" pTooltip="קו חוצה (מחיקה)"><s>S</s></button>
          <button type="button" class="it-mark" (click)="highlight()" pTooltip="הדגשה בצבע">A</button>
          <button type="button" (click)="exec('insertOrderedList')" pTooltip="רשימה ממוספרת"><i class="pi pi-list"></i>1</button>
          <button type="button" (click)="exec('insertUnorderedList')" pTooltip="רשימת נקודות"><i class="pi pi-list"></i></button>
          <button type="button" (click)="exec('removeFormat')" pTooltip="ניקוי עיצוב"><i class="pi pi-eraser"></i></button>
          <span class="it-spacer"></span>
          <button type="button" class="it-reset" *ngIf="resetLabel" (click)="reset.emit()">
            <i class="pi pi-replay"></i> {{ resetLabel }}
          </button>
        </div>
        <div #editor class="it-editor" contenteditable="true" dir="rtl" (input)="emit()" (blur)="emit()"></div>
      </div>
    </div>
  `,
  styles: [`
    :host { display: block; min-width: 0; max-width: 100%; }
    .instruction-text { min-width: 0; overflow: hidden; border: 1px solid var(--border); border-radius: var(--radius-xs); background: var(--card-bg); margin-bottom: 0.5rem; }
    .it-header { all: unset; box-sizing: border-box; display: flex; align-items: center; gap: 0.5rem; width: 100%;
      padding: 0.55rem 0.75rem; cursor: pointer; }
    .it-header:focus-visible { outline: 2px solid var(--primary-border); border-radius: var(--radius-xs); }
    .it-title { font-weight: 600; white-space: nowrap; }
    .it-badge { font-size: 0.72rem; background: var(--primary-tint-strong); color: var(--primary-darker); border-radius: var(--radius-pill); padding: 0.05rem 0.5rem; white-space: nowrap; }
    .it-preview { color: var(--muted-foreground); font-size: 0.82rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; flex: 1; min-width: 0; }
    .it-body { padding: 0 0.75rem 0.75rem; }
    .it-toolbar { display: flex; flex-wrap: wrap; gap: 0.25rem; padding: 0.35rem 0; border-bottom: 1px solid var(--surface-subtle); margin-bottom: 0.4rem; }
    .it-toolbar button { border: 1px solid var(--border); background: var(--card-bg); border-radius: var(--radius-xs); min-width: 2rem; height: 2rem;
      cursor: pointer; display: inline-flex; align-items: center; justify-content: center; gap: 0.15rem; font-size: 0.85rem; }
    .it-toolbar button:hover { background: var(--primary-tint); border-color: var(--primary-border); }
    .it-mark { background: #fde047 !important; font-weight: 700; }
    .it-spacer { flex: 1; }
    .it-reset { padding: 0 0.6rem; color: var(--muted-foreground); }
    .it-editor { min-height: 4rem; padding: 0.4rem 0.6rem; border-radius: var(--radius-xs); outline: none; line-height: 1.6; background: var(--card-bg);
      border: 1px solid var(--surface-subtle); }
    .it-editor:focus { border-color: var(--primary-border); box-shadow: var(--focus-ring); }
    :host ::ng-deep .it-editor mark { background: #fde047; }
    :host ::ng-deep .it-editor p { margin: 0 0 0.35rem; }
    :host ::ng-deep .it-editor ol, :host ::ng-deep .it-editor ul { margin: 0 0 0.35rem; padding-inline-start: 1.4rem; }
  `]
})
export class InstructionTextComponent implements AfterViewInit, OnChanges {
  @Input() title = '';
  @Input() html: string | null = '';
  /** Small badge, e.g. "שונה לאירוע הזה". */
  @Input() customLabel: string | null = null;
  /** When set, shows a button that emits `reset`. */
  @Input() resetLabel: string | null = null;
  @Input() open = false;
  @Output() htmlChange = new EventEmitter<string>();
  @Output() reset = new EventEmitter<void>();
  @ViewChild('editor') editorRef?: ElementRef<HTMLDivElement>;

  private lastEmitted: string | null = null;

  get preview(): string {
    const div = document.createElement('div');
    // Separate list items / paragraphs so the one-line preview stays readable.
    div.innerHTML = normalizeRichText(this.html || '').replace(/<\/(li|p)>|<br>/g, ' · ');
    return (div.textContent || '').replace(/\s+/g, ' ').replace(/^[\s·]+|[\s·]+$/g, '').replace(/(\s·\s)+/g, ' · ');
  }

  ngAfterViewInit(): void {
    this.render();
  }

  ngOnChanges(changes: SimpleChanges): void {
    // Re-render only for outside changes (reset / load), never for our own typing (keeps the caret).
    if (changes['html'] && this.html !== this.lastEmitted) {
      this.render();
    }
  }

  toggle(): void {
    this.open = !this.open;
  }

  exec(command: string): void {
    this.editorRef?.nativeElement.focus();
    document.execCommand('styleWithCSS', false, 'false');
    document.execCommand(command, false);
    this.emit();
  }

  highlight(): void {
    this.editorRef?.nativeElement.focus();
    document.execCommand('styleWithCSS', false, 'true');
    document.execCommand('hiliteColor', false, '#fde047');
    document.execCommand('styleWithCSS', false, 'false');
    this.emit();
  }

  emit(): void {
    const el = this.editorRef?.nativeElement;
    if (!el) return;
    const html = normalizeRichText(el.innerHTML);
    if (html === this.lastEmitted) return;
    this.lastEmitted = html;
    this.htmlChange.emit(html);
  }

  private render(): void {
    const el = this.editorRef?.nativeElement;
    if (!el) return;
    const html = normalizeRichText(this.html || '');
    el.innerHTML = html; // normalized to the allow-list below; the server sanitizes again on save
    this.lastEmitted = html;
  }
}

const INLINE: Record<string, string> = { B: 'b', STRONG: 'b', U: 'u', S: 's', STRIKE: 's', DEL: 's', MARK: 'mark' };
const BLOCK: Record<string, string> = { P: 'p', DIV: 'p', UL: 'ul', OL: 'ol', LI: 'li' };

/** Keeps only p/br/ol/ul/li/b/u/s/mark without attributes; highlight spans become <mark>. */
export function normalizeRichText(html: string): string {
  const source = document.createElement('div');
  source.innerHTML = html || '';
  const walk = (node: Node): string => {
    if (node.nodeType === Node.TEXT_NODE) {
      return escapeHtml(node.textContent || '');
    }
    if (node.nodeType !== Node.ELEMENT_NODE) return '';
    const el = node as HTMLElement;
    const inner = Array.from(el.childNodes).map(walk).join('');
    if (el.tagName === 'BR') return '<br>';
    if (['SCRIPT', 'STYLE'].includes(el.tagName)) return '';
    let tag = INLINE[el.tagName] || BLOCK[el.tagName] || '';
    if (el.tagName === 'SPAN' || el.tagName === 'FONT') {
      const style = el.style;
      const background = style.backgroundColor;
      if (background && background !== 'transparent' && !background.startsWith('rgba(0, 0, 0, 0')) tag = 'mark';
      else if (style.fontWeight === 'bold' || Number(style.fontWeight) >= 600) tag = 'b';
      else if (style.textDecoration.includes('line-through') || style.textDecorationLine.includes('line-through')) tag = 's';
      else if (style.textDecoration.includes('underline') || style.textDecorationLine.includes('underline')) tag = 'u';
    }
    return tag ? `<${tag}>${inner}</${tag}>` : inner;
  };
  return Array.from(source.childNodes).map(walk).join('').trim();
}

function escapeHtml(text: string): string {
  return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}
