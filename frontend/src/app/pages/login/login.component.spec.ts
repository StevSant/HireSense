import { HttpErrorResponse } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, Router, convertToParamMap } from '@angular/router';
import { Subject, of, throwError } from 'rxjs';
import { describe, expect, it, vi } from 'vitest';
import { LoginComponent } from './login.component';
import { AuthService } from '../../core/services/auth.service';

interface SessionUser {
  username: string;
  role: string;
}

function makeAuth(over: Partial<Record<string, unknown>> = {}) {
  return {
    login: () => of<SessionUser | null>({ username: 'admin', role: 'admin' }),
    ...over,
  };
}

describe('LoginComponent', () => {
  function mount(auth: unknown, router: unknown = { navigate: () => {} }, returnUrl?: string) {
    TestBed.configureTestingModule({
      imports: [LoginComponent],
      providers: [
        { provide: AuthService, useValue: auth },
        { provide: Router, useValue: router },
        {
          provide: ActivatedRoute,
          useValue: {
            snapshot: { queryParamMap: convertToParamMap(returnUrl ? { returnUrl } : {}) },
          },
        },
      ],
    });
    const fixture = TestBed.createComponent(LoginComponent);
    fixture.detectChanges();
    return fixture;
  }

  it('navigates to the dashboard on a successful login', () => {
    const navigate = vi.fn();
    const fixture = mount(makeAuth(), { navigate });
    const cmp = fixture.componentInstance;

    cmp.onSubmit();

    expect(navigate).toHaveBeenCalledWith(['/dashboard']);
    expect(cmp.loading()).toBe(false);
  });

  it('returns to the page the guard interrupted', () => {
    const navigateByUrl = vi.fn();
    const fixture = mount(makeAuth(), { navigateByUrl }, '/dashboard/applications?add=x');

    fixture.componentInstance.onSubmit();

    expect(navigateByUrl).toHaveBeenCalledWith('/dashboard/applications?add=x');
  });

  it('ignores a return address outside the app', () => {
    const navigate = vi.fn();
    const fixture = mount(makeAuth(), { navigate }, 'https://evil.example');

    fixture.componentInstance.onSubmit();

    expect(navigate).toHaveBeenCalledWith(['/dashboard']);
  });

  it('reports a failed session probe rather than blaming the credential', () => {
    const navigate = vi.fn();
    const fixture = mount(makeAuth({ login: () => of<SessionUser | null>(null) }), { navigate });
    const cmp = fixture.componentInstance;

    cmp.onSubmit();

    expect(navigate).not.toHaveBeenCalled();
    expect(cmp.error()).toBe(
      'Signed in, but the session was not established — check that cookies are enabled for this site.',
    );
    expect(cmp.loading()).toBe(false);
  });

  it('clears the loading signal on a failed login and surfaces an error', () => {
    const fixture = mount(makeAuth({ login: () => throwError(() => new Error('nope')) }));
    const cmp = fixture.componentInstance;

    cmp.onSubmit();

    expect(cmp.loading()).toBe(false);
    expect(cmp.error()).toBe('Sign-in failed unexpectedly — see the browser console for details.');
  });

  it('surfaces the real reason a login was rejected instead of a blanket message', () => {
    const fixture = mount(
      makeAuth({
        login: () =>
          throwError(() => new HttpErrorResponse({ status: 429, url: '/api/auth/login' })),
      }),
    );
    const cmp = fixture.componentInstance;

    cmp.onSubmit();

    expect(cmp.error()).toBe('Too many login attempts — wait a few minutes and try again.');
  });

  it('keeps loading true while the login request is in flight', () => {
    const pending = new Subject<SessionUser | null>();
    const fixture = mount(makeAuth({ login: () => pending.asObservable() }));
    const cmp = fixture.componentInstance;

    cmp.onSubmit();
    expect(cmp.loading()).toBe(true);

    pending.next({ username: 'admin', role: 'admin' });
    pending.complete();
    expect(cmp.loading()).toBe(false);
  });
});
