from fastapi import APIRouter

from . import (
    advisor,
    automation,
    backup,
    collect,
    discovery,
    exports,
    facets,
    guides,
    jobs,
    opportunities,
    papers,
    people,
    professors_discover,
    reference,
    stats,
    targets,
    trends,
    user,
    vocab,
)


def build_api_router() -> APIRouter:
    api = APIRouter()
    for r in (
        reference.universities,
        reference.sources,
        reference.webinars,
        opportunities.router,
        professors_discover.router,
        people.professors,
        people.papers,
        people.collections,
        user.outreach,
        user.templates,
        user.profile,
        user.interest_profiles,
        user.applications,
        user.saved_searches,
        user.settings,
        user.run_log,
        stats.router,
        collect.router,
        guides.router,
        exports.router,
        backup.router,
        papers.papers_router,
        papers.library_router,
        papers.citations_router,
        papers.check_router,
        discovery.router,
        trends.router,
        vocab.router,
        facets.router,
        targets.router,
        automation.router,
        jobs.router,
        advisor.router,
    ):
        api.include_router(r)
    return api
