# Blanket Run API contract

All data is JSON. Protected endpoints require `Authorization: Bearer <Cognito ID token>`. The authenticated user ID and role come from verified JWT claims, never from request JSON.

| Method | Path | Access | Request body |
|---|---|---|---|
| POST | `/auth/register` | Public | `{email,password,fullName,role,shelterName?,location?,phone?}` |
| POST | `/auth/login` | Public | `{email,password}` |
| GET | `/stats` | Public | — |
| GET | `/me` | Any signed-in role | — |
| GET | `/donations` | Donor: own donations; Shelter: open supply | — |
| POST | `/donations` | Donor | `{itemType,quantity,condition,pickupLocation,description}` |
| GET | `/donations/{id}` | Donor owner; Shelter if still open (sanitized) | — |
| PATCH | `/donations/{id}/status` | Donor owner | `{status:"cancelled"}` only before matching |
| GET | `/requests` | Shelter: own requests | — |
| POST | `/requests` | Shelter | `{itemType,quantity,urgency,location}` |
| GET | `/requests/{id}` | Shelter owner | — |
| PATCH | `/requests/{id}/status` | Shelter owner | `{status:"cancelled"}` only before matching |
| GET | `/tasks/available` | Volunteer | — |
| POST | `/tasks/{id}/claim` | Volunteer | Empty body |
| GET | `/tasks/mine` | Volunteer | — |
| PATCH | `/tasks/{id}/status` | Volunteer who claimed task | `{status:"picked_up"}` then `in_transit` then `delivered` |

## Statuses

- Donation `status`: `available`, `claimed`, `in_transit`, `delivered`, `cancelled`.
- Shelter request `status`: `pending`, `matched`, `in_transit`, `fulfilled`, `cancelled`.
- Shelter request `deliveryStatus`: `null`, `assigned`, `picked_up`, `in_transit`, `delivered`.
- Delivery task `status`: `available`, `assigned`, `picked_up`, `in_transit`, `delivered`.

Donation and request statuses are derived from quantity and task counters on read. They are not separately mutable by a browser client.

## Delivery address visibility

- Donor sees the exact pickup address of their own donation.
- Shelter sees only a coarse `pickupArea` for available donations.
- Volunteer sees only coarse pickup and destination labels in `GET /tasks/available`; donor notes are withheld before claim.
- The volunteer gets the exact pickup and destination details after claiming, through the claim response and `GET /tasks/mine`.

## Errors

Errors use `{message,code}`. Common codes: `VALIDATION_ERROR`, `UNAUTHENTICATED`, `FORBIDDEN_ROLE`, `NOT_FOUND`, `NOT_CANCELLABLE`, `TASK_ALREADY_CLAIMED`, `INVALID_TRANSITION`, `EMAIL_EXISTS`, `INTERNAL_ERROR`.
