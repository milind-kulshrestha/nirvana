// The one canonical "selected/active" treatment across the app (#112).
// Tint + accent text, no border. Radius and font-weight come from each
// component's own shape — keep them out of this token so a pill stays a pill
// and a tab stays a tab. Apply alongside the component's base classes.
export const selectedClasses = 'bg-primary/10 text-primary';
