# Treasure Travel mobile (prototype)

An Expo / React Native client for the planner API in `../app`: sign in, send a trip request, read itinerary cards, share, start over. It holds no provider keys and stores no passwords. It has not been run on a device, signed or submitted to any app store.

```bash
npm ci && cp .env.example .env     # set EXPO_PUBLIC_API_URL to your https site
npm run typecheck && npm test
npx expo start
```

It talks to `/api/session`, `/api/login`, `/api/logout`, `/api/chat` and `/api/reset` with a cookie session and a CSRF token. The server also has `/api/signup` and `/api/account/delete`; the app has no screens for them yet, and the App Store requires in-app account deletion before release.

`EXPO_PUBLIC_*` values ship inside the app, so never put keys there.
