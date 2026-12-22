from __future__ import annotations



def _openapi_spec():
    match_schema = {
        "type": "object",
        "required": ["home_team", "away_team", "date", "time"],
        "properties": {
            "home_team": {"type": "string"},
            "away_team": {"type": "string"},
            "date": {"type": "string", "format": "date"},
            "time": {"type": "string", "pattern": "^\\\\d{2}:\\\\d{2}$"},
            "round": {"type": "integer", "minimum": 1},
            "stage": {"type": "string"},
        },
    }
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "TOTISH Agent API",
            "version": "2.0.0",
            "description": (
                "Private administration API for TOTISH RPL matches. "
                "Read operations are safe. Before create/result writes, "
                "show the intended change and obtain explicit user confirmation."
            ),
        },
        "servers": [{"url": "https://totish.ru/api/agent/v1"}],
        "paths": {
            "/capabilities": {
                "get": {
                    "operationId": "getTotishCapabilities",
                    "summary": "Get agent capabilities and safety rules.",
                    "responses": {"200": {"description": "Capabilities"}},
                }
            },
            "/teams": {
                "get": {
                    "operationId": "getRplTeams",
                    "summary": "Get canonical RPL team names.",
                    "parameters": [{
                        "name": "tournament", "in": "query",
                        "schema": {"type": "string", "default": "rpl"},
                    }],
                    "responses": {"200": {"description": "RPL teams"}},
                }
            },
            "/matches": {
                "get": {
                    "operationId": "getRplMatches",
                    "summary": "List RPL matches stored in TOTISH.",
                    "parameters": [
                        {"name": "status", "in": "query", "schema": {"type": "string"}},
                        {"name": "date", "in": "query", "schema": {"type": "string", "format": "date"}},
                        {"name": "limit", "in": "query", "schema": {"type": "integer", "minimum": 1, "maximum": 200}},
                    ],
                    "responses": {"200": {"description": "Matches"}},
                },
                "post": {
                    "operationId": "createRplMatches",
                    "summary": "Create validated RPL matches.",
                    "description": (
                        "WRITE ACTION. Requires confirmation_id returned by previewRplMatches. "
                        "The token is bound to the exact validated batch and is single-use."
                    ),
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {
                            "type": "object",
                            "required": ["matches", "confirmation_id"],
                            "properties": {
                                "matches": {"type": "array", "maxItems": 32, "items": match_schema},
                                "confirmation_id": {"type": "integer", "description": "Numeric confirmation id returned by the matching preview action. Preferred for ChatGPT actions."},
                                "confirmation_handle": {"type": "string", "description": "Legacy short-lived confirmation handle."},
                                "confirmation_token": {"type": "string", "description": "Legacy fallback; use confirmation_id for new clients."},
                            },
                        }}},
                    },
                    "responses": {"201": {"description": "Created"}, "422": {"description": "Rejected"}},
                },
            },
            "/matches/upcoming": {
                "get": {
                    "operationId": "getUpcomingRplMatches",
                    "summary": "Get nearest future RPL matches in chronological order.",
                    "parameters": [
                        {"name": "limit", "in": "query",
                         "schema": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20}},
                    ],
                    "responses": {"200": {"description": "Upcoming RPL matches"}},
                }
            },
            "/matches/recent": {
                "get": {
                    "operationId": "getRecentRplMatches",
                    "summary": "Get most recently finished RPL matches, newest first.",
                    "parameters": [
                        {"name": "limit", "in": "query",
                         "schema": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20}},
                    ],
                    "responses": {"200": {"description": "Recently finished RPL matches"}},
                }
            },
            "/matches/find": {
                "get": {
                    "operationId": "findRplMatch",
                    "summary": "Find a match by teams and optionally date.",
                    "parameters": [
                        {"name": "home_team", "in": "query", "required": True, "schema": {"type": "string"}},
                        {"name": "away_team", "in": "query", "required": True, "schema": {"type": "string"}},
                        {"name": "date", "in": "query", "schema": {"type": "string", "format": "date"}},
                    ],
                    "responses": {"200": {"description": "Matches"}, "422": {"description": "Invalid team"}},
                }
            },
            "/matches/preview": {
                "post": {
                    "operationId": "previewRplMatches",
                    "summary": "Validate/deduplicate matches without writing.",
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {
                            "type": "object",
                            "required": ["matches"],
                            "properties": {"matches": {"type": "array", "maxItems": 32, "items": match_schema}},
                        }}},
                    },
                    "responses": {"200": {"description": "Ready"}, "422": {"description": "Rejected"}},
                }
            },
            "/matches/{match_id}/result/preview": {
                "post": {
                    "operationId": "previewRplMatchResult",
                    "summary": "Preview an RPL result before writing.",
                    "description": "READ-ONLY for match data. Returns confirmation_id bound to this exact result when allowed.",
                    "parameters": [{"name": "match_id", "in": "path", "required": True, "schema": {"type": "integer"}}],
                    "requestBody": {"required": True, "content": {"application/json": {"schema": {
                        "type": "object",
                        "required": ["home_score", "away_score"],
                        "properties": {
                            "home_score": {"type": "integer", "minimum": 0, "maximum": 99},
                            "away_score": {"type": "integer", "minimum": 0, "maximum": 99}
                        }
                    }}}},
                    "responses": {"200": {"description": "Preview"}, "404": {"description": "Not found"}, "409": {"description": "Conflict"}, "422": {"description": "Invalid score"}}
                }
            },
            "/matches/{match_id}/result": {
                "post": {
                    "operationId": "setRplMatchResult",
                    "summary": "Set match result and recalculate points.",
                    "description": (
                        "WRITE ACTION. Find the match first and execute only after "
                        "explicit user confirmation. A different existing result is rejected."
                    ),
                    "parameters": [{
                        "name": "match_id", "in": "path", "required": True,
                        "schema": {"type": "integer"},
                    }],
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {
                            "type": "object",
                            "required": ["home_score", "away_score", "confirmation_id"],
                            "properties": {
                                "home_score": {"type": "integer", "minimum": 0, "maximum": 99},
                                "away_score": {"type": "integer", "minimum": 0, "maximum": 99},
                                "confirmation_id": {"type": "integer", "description": "Numeric confirmation id returned by the matching preview action. Preferred for ChatGPT actions."},
                                "confirmation_handle": {"type": "string", "description": "Legacy short-lived confirmation handle."},
                                "confirmation_token": {"type": "string", "description": "Legacy fallback; use confirmation_id for new clients."},
                            },
                        }}},
                    },
                    "responses": {
                        "200": {"description": "Saved"},
                        "404": {"description": "Not found"},
                        "409": {"description": "Different result already exists"},
                    },
                }
            },
            "/russian-cup/teams": {
                "get": {
                    "operationId": "getRussianCupTeams",
                    "summary": "Get canonical Russian Cup team names.",
                    "responses": {"200": {"description": "Russian Cup teams"}},
                }
            },
            "/russian-cup/matches": {
                "get": {
                    "operationId": "getRussianCupMatches",
                    "summary": "List Russian Cup matches stored in TOTISH.",
                    "parameters": [
                        {"name": "status", "in": "query", "schema": {"type": "string"}},
                        {"name": "date", "in": "query", "schema": {"type": "string", "format": "date"}},
                        {"name": "limit", "in": "query", "schema": {"type": "integer", "minimum": 1, "maximum": 200}},
                    ],
                    "responses": {"200": {"description": "Russian Cup matches"}},
                },
                "post": {
                    "operationId": "createRussianCupMatches",
                    "summary": "Create validated Russian Cup matches.",
                    "description": "WRITE ACTION. Requires confirmation_id returned by previewRussianCupMatches. The token is bound to the exact validated batch and is single-use.",
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {
                            "type": "object", "required": ["matches", "confirmation_id"],
                            "properties": {
                                "matches": {"type": "array", "maxItems": 32, "items": match_schema},
                                "confirmation_id": {"type": "integer", "description": "Numeric confirmation id returned by the matching preview action. Preferred for ChatGPT actions."},
                                "confirmation_handle": {"type": "string", "description": "Legacy short-lived confirmation handle."},
                                "confirmation_token": {"type": "string", "description": "Legacy fallback; use confirmation_id for new clients."},
                            },
                        }}},
                    },
                    "responses": {"201": {"description": "Created"}, "422": {"description": "Rejected"}},
                },
            },
            "/russian-cup/matches/upcoming": {
                "get": {
                    "operationId": "getUpcomingRussianCupMatches",
                    "summary": "Get nearest future Russian Cup matches in chronological order.",
                    "parameters": [{"name": "limit", "in": "query", "schema": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20}}],
                    "responses": {"200": {"description": "Upcoming Russian Cup matches"}},
                }
            },
            "/russian-cup/matches/recent": {
                "get": {
                    "operationId": "getRecentRussianCupMatches",
                    "summary": "Get most recently finished Russian Cup matches, newest first.",
                    "parameters": [{"name": "limit", "in": "query", "schema": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20}}],
                    "responses": {"200": {"description": "Recently finished Russian Cup matches"}},
                }
            },
            "/russian-cup/matches/find": {
                "get": {
                    "operationId": "findRussianCupMatch",
                    "summary": "Find a Russian Cup match by teams and optionally date.",
                    "parameters": [
                        {"name": "home_team", "in": "query", "required": True, "schema": {"type": "string"}},
                        {"name": "away_team", "in": "query", "required": True, "schema": {"type": "string"}},
                        {"name": "date", "in": "query", "schema": {"type": "string", "format": "date"}},
                    ],
                    "responses": {"200": {"description": "Matches"}, "422": {"description": "Invalid team"}},
                }
            },
            "/russian-cup/matches/preview": {
                "post": {
                    "operationId": "previewRussianCupMatches",
                    "summary": "Validate/deduplicate Russian Cup matches without writing.",
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {
                            "type": "object", "required": ["matches"],
                            "properties": {"matches": {"type": "array", "maxItems": 32, "items": match_schema}},
                        }}},
                    },
                    "responses": {"200": {"description": "Ready"}, "422": {"description": "Rejected"}},
                }
            },
            "/russian-cup/matches/{match_id}/result/preview": {
                "post": {
                    "operationId": "previewRussianCupMatchResult",
                    "summary": "Preview a Russian Cup result before writing.",
                    "description": "READ-ONLY for match data. Returns confirmation_id bound to this exact result when allowed.",
                    "parameters": [{"name": "match_id", "in": "path", "required": True, "schema": {"type": "integer"}}],
                    "requestBody": {"required": True, "content": {"application/json": {"schema": {
                        "type": "object",
                        "required": ["home_score", "away_score"],
                        "properties": {
                            "home_score": {"type": "integer", "minimum": 0, "maximum": 99},
                            "away_score": {"type": "integer", "minimum": 0, "maximum": 99}
                        }
                    }}}},
                    "responses": {"200": {"description": "Preview"}, "404": {"description": "Not found"}, "409": {"description": "Conflict"}, "422": {"description": "Invalid score"}}
                }
            },
            "/russian-cup/matches/{match_id}/result": {
                "post": {
                    "operationId": "setRussianCupMatchResult",
                    "summary": "Set Russian Cup match result and recalculate points.",
                    "description": "WRITE ACTION. Find the match first and execute only after explicit user confirmation. A different existing result is rejected.",
                    "parameters": [{"name": "match_id", "in": "path", "required": True, "schema": {"type": "integer"}}],
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {
                            "type": "object", "required": ["home_score", "away_score", "confirmation_id"],
                            "properties": {
                                "home_score": {"type": "integer", "minimum": 0, "maximum": 99},
                                "away_score": {"type": "integer", "minimum": 0, "maximum": 99},
                                "confirmation_id": {"type": "integer", "description": "Numeric confirmation id returned by the matching preview action. Preferred for ChatGPT actions."},
                                "confirmation_handle": {"type": "string", "description": "Legacy short-lived confirmation handle."},
                                "confirmation_token": {"type": "string", "description": "Legacy fallback; use confirmation_id for new clients."},
                            },
                        }}},
                    },
                    "responses": {
                        "200": {"description": "Saved"},
                        "404": {"description": "Not found"},
                        "409": {"description": "Different result already exists"},
                    },
                }
            },

            "/matches/reconcile": {
                "post": {
                    "operationId": "reconcileRplMatches",
                    "summary": "Compare a candidate RPL schedule with TOTISH without writing.",
                    "description": "READ-ONLY. Split a full candidate round into missing, existing and invalid matches. Use before creating matches collected from external sources.",
                    "requestBody": {"required": True, "content": {"application/json": {"schema": {
                        "type": "object", "required": ["matches"],
                        "properties": {"matches": {"type": "array", "maxItems": 32, "items": match_schema}}
                    }}}},
                    "responses": {"200": {"description": "Reconciliation result"}}
                }
            },
            "/russian-cup/matches/reconcile": {
                "post": {
                    "operationId": "reconcileRussianCupMatches",
                    "summary": "Compare a candidate Russian Cup schedule with TOTISH without writing.",
                    "description": "READ-ONLY. Split a full candidate round into missing, existing and invalid matches. Use before creating matches collected from external sources.",
                    "requestBody": {"required": True, "content": {"application/json": {"schema": {
                        "type": "object", "required": ["matches"],
                        "properties": {"matches": {"type": "array", "maxItems": 32, "items": match_schema}}
                    }}}},
                    "responses": {"200": {"description": "Reconciliation result"}}
                }
            },

            "/matches/{match_id}/schedule/preview": {
                "post": {
                    "operationId": "previewRplMatchScheduleUpdate",
                    "summary": "Preview a date/time change for an existing RPL match without writing.",
                    "description": (
                        "READ-ONLY. Find the match first. Show the current and requested schedule. "
                        "Do not call the write action until the user explicitly confirms."
                    ),
                    "parameters": [{"name": "match_id", "in": "path", "required": True, "schema": {"type": "integer"}}],
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {
                            "type": "object", "required": ["date", "time"],
                            "properties": {
                                "date": {"type": "string", "format": "date"},
                                "time": {"type": "string", "pattern": "^([01]\\\\d|2[0-3]):[0-5]\\\\d$"},
                            },
                        }}},
                    },
                    "responses": {
                        "200": {"description": "Preview"},
                        "404": {"description": "Match not found"},
                        "409": {"description": "Unsafe/conflicting update"},
                        "422": {"description": "Invalid schedule"},
                    },
                }
            },
            "/matches/{match_id}/schedule": {
                "post": {
                    "operationId": "updateRplMatchSchedule",
                    "summary": "Update date/time of an existing RPL match.",
                    "description": (
                        "WRITE ACTION. Call previewRplMatchScheduleUpdate first and execute only "
                        "after explicit user confirmation. Only SCHEDULED, TIMED and POSTPONED "
                        "matches may be changed. The deadline is recalculated automatically."
                    ),
                    "parameters": [{"name": "match_id", "in": "path", "required": True, "schema": {"type": "integer"}}],
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {
                            "type": "object", "required": ["date", "time", "confirmation_id"],
                            "properties": {
                                "date": {"type": "string", "format": "date"},
                                "time": {"type": "string", "pattern": "^([01]\\\\d|2[0-3]):[0-5]\\\\d$"},
                                "confirmation_id": {"type": "integer", "description": "Numeric confirmation id returned by the matching preview action. Preferred for ChatGPT actions."},
                                "confirmation_handle": {"type": "string", "description": "Legacy short-lived confirmation handle."},
                                "confirmation_token": {"type": "string", "description": "Legacy fallback; use confirmation_id for new clients."},
                            },
                        }}},
                    },
                    "responses": {
                        "200": {"description": "Updated"},
                        "404": {"description": "Match not found"},
                        "409": {"description": "Unsafe/conflicting update"},
                        "422": {"description": "Invalid schedule"},
                    },
                }
            },
            "/russian-cup/matches/{match_id}/schedule/preview": {
                "post": {
                    "operationId": "previewRussianCupMatchScheduleUpdate",
                    "summary": "Preview a date/time change for an existing Russian Cup match without writing.",
                    "description": (
                        "READ-ONLY. Find the match first. Show the current and requested schedule. "
                        "Do not call the write action until the user explicitly confirms."
                    ),
                    "parameters": [{"name": "match_id", "in": "path", "required": True, "schema": {"type": "integer"}}],
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {
                            "type": "object", "required": ["date", "time"],
                            "properties": {
                                "date": {"type": "string", "format": "date"},
                                "time": {"type": "string", "pattern": "^([01]\\\\d|2[0-3]):[0-5]\\\\d$"},
                            },
                        }}},
                    },
                    "responses": {
                        "200": {"description": "Preview"},
                        "404": {"description": "Match not found"},
                        "409": {"description": "Unsafe/conflicting update"},
                        "422": {"description": "Invalid schedule"},
                    },
                }
            },
            "/russian-cup/matches/{match_id}/schedule": {
                "post": {
                    "operationId": "updateRussianCupMatchSchedule",
                    "summary": "Update date/time of an existing Russian Cup match.",
                    "description": (
                        "WRITE ACTION. Call previewRussianCupMatchScheduleUpdate first and execute "
                        "only after explicit user confirmation. Only SCHEDULED, TIMED and POSTPONED "
                        "matches may be changed. The deadline is recalculated automatically."
                    ),
                    "parameters": [{"name": "match_id", "in": "path", "required": True, "schema": {"type": "integer"}}],
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {
                            "type": "object", "required": ["date", "time", "confirmation_id"],
                            "properties": {
                                "date": {"type": "string", "format": "date"},
                                "time": {"type": "string", "pattern": "^([01]\\\\d|2[0-3]):[0-5]\\\\d$"},
                                "confirmation_id": {"type": "integer", "description": "Numeric confirmation id returned by the matching preview action. Preferred for ChatGPT actions."},
                                "confirmation_handle": {"type": "string", "description": "Legacy short-lived confirmation handle."},
                                "confirmation_token": {"type": "string", "description": "Legacy fallback; use confirmation_id for new clients."},
                            },
                        }}},
                    },
                    "responses": {
                        "200": {"description": "Updated"},
                        "404": {"description": "Match not found"},
                        "409": {"description": "Unsafe/conflicting update"},
                        "422": {"description": "Invalid schedule"},
                    },
                }
            },

            "/admin-attention": {
                "get": {
                    "operationId": "getTotishAdminAttention",
                    "summary": "Check TOTISH RPL and Russian Cup data for issues requiring administrator attention.",
                    "description": (
                        "READ-ONLY. Checks active RPL and Russian Cup matches for data problems: "
                        "missing schedule/deadline, invalid scores, overdue unfinished matches and exact duplicates. "
                        "Never changes data."
                    ),
                    "responses": {
                        "200": {"description": "Administrative attention report"},
                        "401": {"description": "Unauthorized"},
                        "404": {"description": "Required active tournament not found"},
                    },
                }
            },

            "/users/activity": {
                "get": {
                    "operationId": "getTotishUsers",
                    "summary": "List TOTISH users and their last authenticated activity.",
                    "description": "READ-ONLY. last_seen reflects authenticated activity and is refreshed at most once every 10 minutes. Never returns passwords or prediction scores.",
                    "parameters": [{"name": "limit", "in": "query", "schema": {"type": "integer", "minimum": 1, "maximum": 200}}],
                    "responses": {"200": {"description": "User activity list"}}
                }
            },
            "/users/{user_id}/activity": {
                "get": {
                    "operationId": "getTotishUserActivity",
                    "summary": "Get activity and prediction participation for one TOTISH user.",
                    "description": "READ-ONLY. Shows last activity and which matches have a prediction, but never exposes predicted scores. Prediction creation time is not stored.",
                    "parameters": [{"name": "user_id", "in": "path", "required": True, "schema": {"type": "integer"}}],
                    "responses": {"200": {"description": "User activity"}, "404": {"description": "User not found"}}
                }
            },
            "/matches/{match_id}/prediction-participation": {
                "get": {
                    "operationId": "getMatchPredictionParticipation",
                    "summary": "Show which participants have or have not predicted a match.",
                    "description": "READ-ONLY. Returns only prediction presence. Never returns home_goals, away_goals or any predicted score.",
                    "parameters": [{"name": "match_id", "in": "path", "required": True, "schema": {"type": "integer"}}],
                    "responses": {"200": {"description": "Participation"}, "404": {"description": "Match not found"}}
                }
            },
            "/prediction-participation": {
                "post": {
                    "operationId": "getTournamentPredictionParticipation",
                    "summary": "Compare prediction completion across a selected set of matches.",
                    "description": "READ-ONLY despite POST. Supply match IDs from a round or date range. Returns who covered which matches and who missed them, without predicted scores.",
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {
                            "type": "object",
                            "required": ["match_ids"],
                            "properties": {
                                "match_ids": {
                                    "type": "array",
                                    "minItems": 1,
                                    "maxItems": 32,
                                    "items": {"type": "integer"}
                                }
                            }
                        }}}
                    },
                    "responses": {"200": {"description": "Participation summary"}, "404": {"description": "Match not found"}, "422": {"description": "Invalid match IDs"}}
                }
            },
        },
        "components": {
            "schemas": {},
            "securitySchemes": {"BearerAuth": {"type": "http", "scheme": "bearer"}}
        },
        "security": [{"BearerAuth": []}],
    }
