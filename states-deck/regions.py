#!/usr/bin/env python3
"""What differs between one map deck and the next.

`build_states_deck.py` is the pipeline and knows nothing about any particular country.
Everything country-shaped lives here: the roster, which subjects get bathymetry, which
suppress their neighbours, and the manifest's identity.

Adding a country means adding a `Region` and nothing else — but read `id_prefix` and
`slug` below before you do, because those two decide deck identity and are the one part
that can't be corrected after publication.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Region:
    key: str                      # --region value
    country: str                  # maptool --country
    deck_id: str                  # manifest deck.id — also the published slug
    deck_name: str
    description: str
    out_name: str                 # built .kennitdeck filename
    id_prefix: str                # person ids are id_prefix + slug
    subjects: tuple               # (subdivision code, displayName, capital or None)
    coastal: frozenset            # subdivision codes that get --bathymetry
    no_context: frozenset = frozenset()   # codes rendered without --context
    about: dict = field(default_factory=dict)  # code -> `about`, overriding "Capital: X."

    def slug(self, code: str) -> str:
        """Filename and id stem for a subdivision code.

        maptool wants an ISO code, which for Mexico carries the country
        (`MX-JAL`) and for the US does not (`OH`). The stem is the distinctive
        part — `jal`, `oh` — because the country is already in `id_prefix`, and
        `mx-state-mx-jal` reads like a mistake even though it would work.
        """
        return code.split("-")[-1].lower()

    def subject_id(self, code: str) -> str:
        return f"{self.id_prefix}{self.slug(code)}"

    def about_for(self, code: str, capital: str | None) -> str:
        if code in self.about:
            return self.about[code]
        return f"Capital: {capital}." if capital else ""


# --- United States -----------------------------------------------------------------
#
# Published as `us-states-maps`. The ids (`state-oh`) are what the app hashes to a
# stable UUID, so they are frozen: changing one wouldn't rename a subject, it would
# create a second one alongside the first in the app of anyone who already has this deck.

US_SUBJECTS = (
    ("AL", "Alabama", "Montgomery"), ("AK", "Alaska", "Juneau"),
    ("AZ", "Arizona", "Phoenix"), ("AR", "Arkansas", "Little Rock"),
    ("CA", "California", "Sacramento"), ("CO", "Colorado", "Denver"),
    ("CT", "Connecticut", "Hartford"), ("DE", "Delaware", "Dover"),
    ("FL", "Florida", "Tallahassee"), ("GA", "Georgia", "Atlanta"),
    ("HI", "Hawaii", "Honolulu"), ("ID", "Idaho", "Boise"),
    ("IL", "Illinois", "Springfield"), ("IN", "Indiana", "Indianapolis"),
    ("IA", "Iowa", "Des Moines"), ("KS", "Kansas", "Topeka"),
    ("KY", "Kentucky", "Frankfort"), ("LA", "Louisiana", "Baton Rouge"),
    ("ME", "Maine", "Augusta"), ("MD", "Maryland", "Annapolis"),
    ("MA", "Massachusetts", "Boston"), ("MI", "Michigan", "Lansing"),
    ("MN", "Minnesota", "Saint Paul"), ("MS", "Mississippi", "Jackson"),
    ("MO", "Missouri", "Jefferson City"), ("MT", "Montana", "Helena"),
    ("NE", "Nebraska", "Lincoln"), ("NV", "Nevada", "Carson City"),
    ("NH", "New Hampshire", "Concord"), ("NJ", "New Jersey", "Trenton"),
    ("NM", "New Mexico", "Santa Fe"), ("NY", "New York", "Albany"),
    ("NC", "North Carolina", "Raleigh"), ("ND", "North Dakota", "Bismarck"),
    ("OH", "Ohio", "Columbus"), ("OK", "Oklahoma", "Oklahoma City"),
    ("OR", "Oregon", "Salem"), ("PA", "Pennsylvania", "Harrisburg"),
    ("RI", "Rhode Island", "Providence"), ("SC", "South Carolina", "Columbia"),
    ("SD", "South Dakota", "Pierre"), ("TN", "Tennessee", "Nashville"),
    ("TX", "Texas", "Austin"), ("UT", "Utah", "Salt Lake City"),
    ("VT", "Vermont", "Montpelier"), ("VA", "Virginia", "Richmond"),
    ("WA", "Washington", "Olympia"), ("WV", "West Virginia", "Charleston"),
    ("WI", "Wisconsin", "Madison"), ("WY", "Wyoming", "Cheyenne"),
)

# Ocean coastline only. Great Lakes shores are deliberately absent — a lake isn't sea
# floor, and --bathymetry pins the colour ramp's floor to sea level, which on a state
# with no ocean just washes its terrain out (Ohio's ~170–500 m becomes flat green).
US_COASTAL = frozenset({
    "AK", "AL", "CA", "CT", "DE", "FL", "GA", "HI", "LA", "MA", "MD",
    "ME", "MS", "NC", "NH", "NJ", "NY", "OR", "RI", "SC", "TX", "VA", "WA"})

UNITED_STATES = Region(
    key="us",
    country="US",
    deck_id="us-states-maps",
    deck_name="US States",
    description="Guess the state from its relief map; the reveal stars the capital "
                "and names its largest cities.",
    out_name="US-State-Maps.kennitdeck",
    id_prefix="state-",
    subjects=US_SUBJECTS,
    coastal=US_COASTAL,
    # Alaska crosses the antimeridian, so maptool projects it with a region-centred
    # Albers fitted to its own landmass — which leaves everything at the frame's edges
    # sheared and rotated. Naming a landmass that doesn't look like itself isn't
    # context, it's noise, and no amount of label placement fixes it. The names
    # (MAGA BURYATDAN, CHUKCHI AUTONOMOUS OKRUG) also sat over dark bathymetry with
    # almost no contrast, and are useless as a clue besides — nobody identifies Alaska
    # by what is across the Bering Strait. The outlines go too, since --context draws
    # lines and names together; for Alaska that's no loss, they're borders over ocean.
    no_context=frozenset({"AK"}),
)


# --- Mexico ------------------------------------------------------------------------
#
# All 32 federal entities: 31 states plus Ciudad de México, which is not a state but
# belongs in a deck about learning the map. Names are Spanish, because that is what
# they are; the common short form rather than the constitutional one, so Michoacán
# rather than Michoacán de Ocampo — a deck teaches the name people use.
#
# maptool's --list still calls MX-DIF "Distrito Federal", the pre-2016 name, because
# Natural Earth does. The deck says Ciudad de México; the code is only a lookup key.
#
# Capitals are the name the MAP prints, which is the one the learner is looking at when
# they read the answer: Oaxaca and Querétaro, not the constitutional Oaxaca de Juárez
# and Santiago de Querétaro. Every entry below was checked against the city maptool
# actually stars, not against memory.

MX_SUBJECTS = (
    ("MX-AGU", "Aguascalientes", "Aguascalientes"),
    ("MX-BCN", "Baja California", "Mexicali"),
    ("MX-BCS", "Baja California Sur", "La Paz"),
    ("MX-CAM", "Campeche", "Campeche"),
    ("MX-CHP", "Chiapas", "Tuxtla Gutiérrez"),
    ("MX-CHH", "Chihuahua", "Chihuahua"),
    ("MX-COA", "Coahuila", "Saltillo"),
    ("MX-COL", "Colima", "Colima"),
    ("MX-DIF", "Ciudad de México", None),
    ("MX-DUR", "Durango", "Durango"),
    ("MX-GUA", "Guanajuato", "Guanajuato"),
    ("MX-GRO", "Guerrero", "Chilpancingo"),
    ("MX-HID", "Hidalgo", "Pachuca"),
    ("MX-JAL", "Jalisco", "Guadalajara"),
    ("MX-MEX", "México", "Toluca"),
    ("MX-MIC", "Michoacán", "Morelia"),
    ("MX-MOR", "Morelos", "Cuernavaca"),
    ("MX-NAY", "Nayarit", "Tepic"),
    ("MX-NLE", "Nuevo León", "Monterrey"),
    ("MX-OAX", "Oaxaca", "Oaxaca"),
    ("MX-PUE", "Puebla", "Puebla"),
    ("MX-QUE", "Querétaro", "Querétaro"),
    ("MX-ROO", "Quintana Roo", "Chetumal"),
    ("MX-SLP", "San Luis Potosí", "San Luis Potosí"),
    ("MX-SIN", "Sinaloa", "Culiacán"),
    ("MX-SON", "Sonora", "Hermosillo"),
    ("MX-TAB", "Tabasco", "Villahermosa"),
    ("MX-TAM", "Tamaulipas", "Ciudad Victoria"),
    ("MX-TLA", "Tlaxcala", "Tlaxcala"),
    ("MX-VER", "Veracruz", "Xalapa"),
    ("MX-YUC", "Yucatán", "Mérida"),
    ("MX-ZAC", "Zacatecas", "Zacatecas"),
)

# Pacific, Gulf of California, Gulf of Mexico and Caribbean coasts alike — all sea, all
# wanting the sea floor drawn. Nuevo León looks coastal on a small map and isn't:
# Tamaulipas reaches the Gulf in front of it.
MX_COASTAL = frozenset({
    "MX-BCN", "MX-BCS", "MX-SON", "MX-SIN", "MX-NAY", "MX-JAL", "MX-COL",
    "MX-MIC", "MX-GRO", "MX-OAX", "MX-CHP",
    "MX-TAM", "MX-VER", "MX-TAB", "MX-CAM", "MX-YUC", "MX-ROO"})

MEXICO = Region(
    key="mx",
    country="MX",
    deck_id="mx-states-maps",
    deck_name="Mexican States",
    description="Guess the Mexican state from its relief map; the reveal stars the "
                "capital and names its largest cities.",
    out_name="Mexico-State-Maps.kennitdeck",
    # Distinct from the US deck's `state-`, because subject ids are global across every
    # deck a user holds: the app hashes them with no deck component and resolves links
    # by scanning every subject in the store. Someone will install both of these.
    id_prefix="mx-state-",
    subjects=MX_SUBJECTS,
    coastal=MX_COASTAL,
    about={
        # Ciudad de México has no capital of its own — it is one. Saying "Capital:
        # Ciudad de México" on a card whose answer is Ciudad de México would be a
        # tautology where the other 31 teach something.
        "MX-DIF": "Mexico's federal capital, and its largest city.",
    },
)


REGIONS = {r.key: r for r in (UNITED_STATES, MEXICO)}
