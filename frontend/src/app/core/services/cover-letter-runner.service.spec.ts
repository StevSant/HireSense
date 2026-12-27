import { TestBed } from '@angular/core/testing';
import { of } from 'rxjs';
import { ApplicationsService } from './applications.service';
import { CoverLetterRunnerService } from './cover-letter-runner.service';

describe('CoverLetterRunnerService', () => {
  it.each([
    ['default', {}],
    ['none', { use_template: false }],
    ['tpl-1', { template_id: 'tpl-1' }],
  ])('sends the %s template choice', (choice, expected) => {
    const generateCoverLetter = vi.fn(() => of({}));
    TestBed.configureTestingModule({
      providers: [{ provide: ApplicationsService, useValue: { generateCoverLetter } }],
    });

    TestBed.inject(CoverLetterRunnerService).run('app-1', 'en', 'concise', choice);

    expect(generateCoverLetter).toHaveBeenCalledWith('app-1', {
      cv_language: 'en',
      tone: 'concise',
      ...expected,
    });
  });
});
