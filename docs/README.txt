SWIPE API DOCUMENTATION
=======================

For the developers of the mobile app, the brand dashboard and the admin panel.
You do not need to know Python or read the backend code.

WHAT IS HERE
  00-start/       Read this first. Rules that apply to every endpoint.
  01-auth/        Sign up, log in, refresh, log out.
  02-brands/      Brand profile (dashboard) and public brand pages (mobile).
  03-categories/  A brand's own categories.
  04-products/    Products, images, sizes, colors and stock.
  05-admin/       Suspending brands and users, hiding products.
  openapi.json    The whole API in OpenAPI format. Use it to generate typed clients, or import
                  it into Postman.

READING ORDER
  1. 00-start/base-url-and-setup.txt
  2. 00-start/authentication.txt     (the most important one)
  3. 00-start/errors.txt
  4. 00-start/data-types.txt, enums.txt and pagination.txt
  5. 00-start/clients.txt            (which endpoints your app needs)
  6. The flows for your app, then the endpoint files as you need them:
       01-auth/flow.txt
       02-brands/brand-onboarding-flow.txt
       04-products/product-rules.txt

WHICH CLIENT USES WHICH FOLDER
  Mobile app:       00-start, 01-auth, and the public endpoints of 02, 03 and 04.
  Brand dashboard:  00-start, 01-auth, 02-brands, 03-categories, 04-products.
  Admin panel:      00-start, 01-auth, 05-admin.

ABOUT THE EXAMPLES
  Every JSON example was produced by calling the real API. Only ids, dates and tokens were
  replaced with fixed values, and tokens are shortened ("eyJhbGci...").

NOT BUILT YET
  Swipe feed, likes, cart, checkout, orders, reviews, notifications, image upload, bulk product
  upload, and forgot/reset/change password. Do not build screens against guessed endpoints.
