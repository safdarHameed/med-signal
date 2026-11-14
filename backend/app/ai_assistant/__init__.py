"""Grounded, read-only AI clinical assistant (Phase 12).

An information and explanation layer over MedSignal's own data: observations, replay
snapshots, data-quality assessments, engine alerts and the risk-model status. It is not a
diagnostic system, gives no treatment recommendations and takes no actions.

Pipeline (``service.ask``):

1. ``safety.screen_question``: deterministic decline of diagnosis, treatment, prediction,
   safety/stability, record-changing and prompt-injection requests (no data retrieved,
   no provider called).
2. ``intents.classify`` + ``context.build_context``: bounded, read-only context from the
   existing domain services (``replay.service.build_snapshot`` etc.), with short source
   references (``O1``, ``A1``, ``Q1`` ...) instead of identifiers.
3. ``privacy.transmission_decision``: only synthetic Virtual Hospital context may reach an
   external provider; MIMIC-derived context stays local.
4. ``prompts`` + ``providers``: one call to the configured provider (no fallback provider).
5. ``validation``: structured parsing, reference and value checks, output safety checks.
   Unsupported claims are labelled; unsafe text is withheld.

When no provider may or can be used, the answer is the retrieved evidence only, clearly
labelled; nothing is generated.
"""
