import { Component, DestroyRef, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';
import { finalize } from 'rxjs';
import { AuthService } from '../../core/services/auth.service';
import { mapLoginError } from './login-error.util';

@Component({
  selector: 'app-login',
  standalone: true,
  imports: [FormsModule],
  templateUrl: './login.component.html',
  styleUrl: './login.component.scss',
})
export class LoginComponent {
  username = signal('');
  password = signal('');
  error = signal('');
  loading = signal(false);

  private readonly route = inject(ActivatedRoute);
  private readonly destroyRef = inject(DestroyRef);

  constructor(
    private auth: AuthService,
    private router: Router,
  ) {}

  /** Back to the page the guard interrupted; only ever inside the app. */
  private openApp(): void {
    const target = this.route.snapshot.queryParamMap.get('returnUrl');
    if (target?.startsWith('/dashboard')) {
      this.router.navigateByUrl(target);
    } else {
      this.router.navigate(['/dashboard']);
    }
  }

  onSubmit(): void {
    // An empty submit can only fail, and every failure counts towards the lockout.
    if (!this.username() || !this.password()) {
      this.error.set(
        'Enter your username and password. If you already did, reload the page and try again.',
      );
      return;
    }
    this.loading.set(true);
    this.error.set('');
    this.auth
      .login(this.username(), this.password())
      .pipe(
        finalize(() => this.loading.set(false)),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({
        next: (user) => {
          if (user) {
            this.openApp();
          } else {
            // A rejected credential arrives on the error path, so reaching here
            // means the credential was accepted but the follow-up /auth/me probe
            // failed — the session cookie never took hold.
            this.error.set(
              'Signed in, but the session was not established — check that cookies are enabled for this site.',
            );
          }
        },
        error: (err: unknown) => {
          this.error.set(mapLoginError(err));
        },
      });
  }
}
