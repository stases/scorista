"""Instrument-row calls on a single effective document revision."""

from scorista import structure


def structure_view(service) -> dict:
    return structure.structure_view(
        service.stitched(),
        service.effective_pages(),
        service.settings,
        service.revision,
        pixels_of=lambda pid: service.pixels(pid)[0],
    )


def match(service, page, block) -> list:
    return structure.match_labels(
        lambda pid: service.pixels(pid)[0],
        service.effective_pages(),
        page,
        block,
        systems=service.stitched().systems,
    )
