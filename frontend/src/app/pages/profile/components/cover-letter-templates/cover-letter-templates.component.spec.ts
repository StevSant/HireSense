import { TestBed } from '@angular/core/testing';
import { Observable, of, throwError } from 'rxjs';
import { ImportedLetter } from '@core/contracts/imported-letter.model';
import { CoverLetterTemplatesService } from '../../../../core/services/cover-letter-templates.service';
import { CoverLetterTemplatesComponent } from './cover-letter-templates.component';

const LETTER = { opening: 'Dear Team,', body: 'I build things.', signature: 'Sincerely,' };

describe('CoverLetterTemplatesComponent', () => {
  let create: ReturnType<typeof vi.fn>;

  function importInto(result: Observable<ImportedLetter>, list: Observable<unknown> = of([])) {
    create = vi.fn(() => of({}));
    TestBed.configureTestingModule({
      imports: [CoverLetterTemplatesComponent],
      providers: [
        {
          provide: CoverLetterTemplatesService,
          useValue: { list: () => list, importFile: () => result, create },
        },
      ],
    });
    const fixture = TestBed.createComponent(CoverLetterTemplatesComponent);
    fixture.detectChanges();
    const target = { files: [new File(['x'], 'Cover_letter.pdf')], value: 'Cover_letter.pdf' };
    fixture.componentInstance.importLetter({ target } as unknown as Event);
    fixture.detectChanges();
    return fixture.componentInstance;
  }

  it('fills the form from an imported letter and saves only on submit', () => {
    const component = importInto(of(LETTER));

    expect(component.editing()).toEqual({ mode: 'new' });
    expect(create).not.toHaveBeenCalled();

    component.save();
    expect(create).toHaveBeenCalledWith({
      ...LETTER,
      name: 'Cover letter',
      tone: 'professional',
      language: 'en',
      is_default: true,
    });
  });

  it('recognizes a Spanish letter', () => {
    const component = importInto(of({ ...LETTER, opening: 'Estimado equipo:' }));

    expect(component.form().language).toBe('es');
  });

  it.each([
    ['a default already exists', of([{ language: 'en', is_default: true }])],
    ['the templates could not be loaded', throwError(() => new Error('down'))],
  ])('does not suggest a new default when %s', (_, list) => {
    expect(importInto(of(LETTER), list).form().is_default).toBe(false);
  });

  it('shows why a file could not be imported', () => {
    const component = importInto(throwError(() => ({ error: { detail: 'No letter text found' } })));

    expect(component.error()).toBe('No letter text found');
    expect(component.editing()).toEqual({ mode: 'closed' });
    expect(component.importing()).toBe(false);
  });
});
