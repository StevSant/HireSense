import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { DashboardComponent } from './dashboard.component';
import { AuthService } from '../../core/services/auth.service';
import { environment } from '../../../environments/environment';

function makeAuth(over: Partial<Record<string, unknown>> = {}) {
  return {
    logout: () => {},
    username: signal<string | null>('ada-user'),
    role: signal<string | null>('user'),
    isAdmin: signal(false),
    ...over,
  };
}

describe('DashboardComponent', () => {
  function mount(auth: unknown = makeAuth()) {
    TestBed.configureTestingModule({
      imports: [DashboardComponent],
      providers: [provideRouter([]), { provide: AuthService, useValue: auth }],
    });
    const fixture = TestBed.createComponent(DashboardComponent);
    fixture.detectChanges();
    return fixture;
  }

  it('renders the navigation shell with the sidebar closed by default', () => {
    const fixture = mount();
    const cmp = fixture.componentInstance;

    expect(cmp.sidebarOpen()).toBe(false);
    expect(fixture.nativeElement.querySelector('aside.sidebar')).not.toBeNull();
    expect(fixture.nativeElement.querySelector('.dashboard-layout.sidebar-open')).toBeNull();
  });

  it('renders exactly six hub links in the sidebar', () => {
    const fixture = mount();
    const links = fixture.nativeElement.querySelectorAll('aside.sidebar nav a');
    expect(links.length).toBe(6);
  });

  it('labels demo mode, links to the repository, and hides admin navigation', () => {
    (environment as unknown as { demo: boolean }).demo = true;

    try {
      const fixture = mount();
      const banner = fixture.nativeElement.querySelector('[data-testid="demo-banner"]');
      const links = fixture.nativeElement.querySelectorAll('aside.sidebar nav a');

      expect(banner.textContent).toContain('Synthetic data');
      expect(banner.textContent).toContain('Read-only');
      expect(banner.querySelector('a').href).toBe('https://github.com/StevSant/HireSense');
      expect(links.length).toBe(5);
    } finally {
      (environment as unknown as { demo: boolean }).demo = false;
    }
  });

  it('highlights the hub that matches the active hub signal', () => {
    const fixture = mount();
    const cmp = fixture.componentInstance;

    cmp.activeHub.set('pipeline');
    fixture.detectChanges();

    const active = fixture.nativeElement.querySelector('aside.sidebar nav a.active');
    expect(active).not.toBeNull();
    expect(active.textContent).toContain('Pipeline');
  });

  it('exposes the hub tab bar for every routed hub, including profile', () => {
    const fixture = mount();
    const cmp = fixture.componentInstance;

    cmp.activeHub.set('discover');
    expect(cmp.hubTabs()?.id).toBe('discover');

    cmp.activeHub.set('admin');
    expect(cmp.hubTabs()?.id).toBe('admin');

    // Profile used to be suppressed here because it rendered its own signal
    // tabs; it now uses the shared routed tab bar like every other hub.
    cmp.activeHub.set('profile');
    expect(cmp.hubTabs()?.id).toBe('profile');
    expect(cmp.hubTabs()?.tabs.map((t) => t.label)).toEqual([
      'CV',
      'Personal details',
      'Apply profile',
      'Sources',
      'Cover letters',
    ]);

    // Today is a single page, so a tab bar with one tab would be noise.
    cmp.activeHub.set('today');
    expect(cmp.hubTabs()).toBeNull();

    cmp.activeHub.set(null);
    expect(cmp.hubTabs()).toBeNull();
  });

  it('toggles and closes the sidebar via signal updates', () => {
    const fixture = mount();
    const cmp = fixture.componentInstance;

    cmp.toggleSidebar();
    expect(cmp.sidebarOpen()).toBe(true);
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('.dashboard-layout.sidebar-open')).not.toBeNull();

    cmp.closeSidebar();
    expect(cmp.sidebarOpen()).toBe(false);
  });

  it('shows the signed-in username and role in the sidebar footer', () => {
    const fixture = mount();
    const identity = fixture.nativeElement.querySelector('.sidebar-footer .sidebar-identity');

    expect(identity.textContent).toContain('ada-user');
    expect(identity.querySelector('.role-badge').textContent).toContain('user');
    expect(identity.querySelector('.role-badge--admin')).toBeNull();
  });

  it('marks the role badge as admin for admin sessions', () => {
    const fixture = mount(
      makeAuth({ role: signal<string | null>('admin'), isAdmin: signal(true) }),
    );

    expect(
      fixture.nativeElement.querySelector('.sidebar-footer .role-badge--admin'),
    ).not.toBeNull();
  });

  it('omits the identity block when no session user is loaded', () => {
    const fixture = mount(makeAuth({ username: signal<string | null>(null) }));

    expect(fixture.nativeElement.querySelector('.sidebar-identity')).toBeNull();
    expect(fixture.nativeElement.querySelector('.logout-btn')).not.toBeNull();
  });

  it('delegates logout to the auth service', () => {
    const logout = vi.fn();
    const fixture = mount(makeAuth({ logout }));

    fixture.componentInstance.logout();

    expect(logout).toHaveBeenCalled();
  });
});
