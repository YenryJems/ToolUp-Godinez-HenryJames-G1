"""Idempotent showcase seeder adding rich Cebu City Service Providers, Clients, Map Jobs, Requests, and Reviews."""

from decimal import Decimal

from django.core.management.base import BaseCommand

from accounts.management.commands.seed_test_accounts import DEMO_PASSWORD
from accounts.models import CustomUser
from accounts.ui_data import ensure_default_categories
from bookings.models import JobPost, JobRequest
from config.constants import get_barangay_coords
from reviews.models import Review
from services.models import ServiceCategory
from technicians.models import TechnicianProfile, VerificationDocument

EXTENDED_SPECIALTIES: tuple[dict, ...] = (
    {
        "slug": "construction",
        "name": "Construction & Masonry",
        "icon": "bi-hammer",
        "description": "Concrete works, hollow block walls, tile setting, roof framing, waterproofing, and home renovations.",
    },
    {
        "slug": "cashier",
        "name": "Cashier & Retail Staff",
        "icon": "bi-cash-register",
        "description": "POS register operation, store opening/closing reconciliation, customer checkout, and retail inventory support.",
    },
    {
        "slug": "security-guard",
        "name": "Security Guard",
        "icon": "bi-shield-check",
        "description": "Licensed residential, condo, commercial, and event security patrols, access control, and CCTV monitoring.",
    },
    {
        "slug": "carpentry",
        "name": "Carpentry & Furniture",
        "icon": "bi-tools",
        "description": "Custom cabinets, door & lock installation, wooden deck repairs, shelving, and furniture assembly.",
    },
    {
        "slug": "aircon-hvac",
        "name": "Aircon & Refrigeration",
        "icon": "bi-snow2",
        "description": "Split-type and window aircon cleaning, freon recharging, compressor checks, and commercial chiller servicing.",
    },
    {
        "slug": "housekeeping",
        "name": "Housekeeping & Cleaning",
        "icon": "bi-stars",
        "description": "Deep condo/home cleaning, post-construction cleanup, upholstery sanitization, and office janitorial.",
    },
    {
        "slug": "painting",
        "name": "Painting & Finishing",
        "icon": "bi-brush-fill",
        "description": "Interior and exterior house painting, skim coating, elastomeric waterproofing, and wood varnishing.",
    },
    {
        "slug": "delivery-logistics",
        "name": "Delivery & Logistics",
        "icon": "bi-truck",
        "description": "Cebu City lipat-bahay helpers, appliance hauling, warehouse loading, and on-demand courier runs.",
    },
    {
        "slug": "event-staff",
        "name": "Event Staff & Catering",
        "icon": "bi-people-fill",
        "description": "Banquet servers, ushering, registration desk crew, stage setup, and event teardown across Cebu City.",
    },
)

EXTRA_MULTI_PROVIDERS: tuple[tuple, ...] = (
    # (username, first, last, primary_slug, extra_slugs, brgy, rate, is_verified, bio)
    ("sp_ramiro", "Ramiro", "Castañeda", "construction", ("carpentry", "painting"), "Lahug", "550.00", True, "Foreman and mason handling concrete pouring, CHB walls, tiling, and residential remodeling."),
    ("sp_danilo", "Danilo", "Bautista", "construction", ("plumbing", "painting"), "Talamban", "500.00", True, "Waterproofing, roof leak repair, plastering, and full bathroom tile renovations."),
    ("sp_claire", "Claire", "Osorio", "cashier", ("event-staff", "housekeeping"), "Mabolo", "350.00", True, "Experienced POS cashier for cafes, pop-up bazaars, and retail stores with cash balancing skills."),
    ("sp_hannah", "Hannah", "Yap", "cashier", ("event-staff",), "Kamputhaw", "360.00", True, "Retail cashier and registration desk specialist near Ayala Center Cebu and IT Park."),
    ("sp_rolando", "Rolando", "Magsaysay", "security-guard", ("delivery-logistics",), "Apas", "420.00", True, "SOSIA-licensed security guard for subdivisions, IT Park offices, and private events."),
    ("sp_edgar", "Edgar", "Pascual", "security-guard", ("event-staff",), "Capitol Site", "410.00", True, "Night-shift commercial guard, crowd control, and VIP gate screening specialist."),
    ("sp_nestor", "Nestor", "Villanueva", "carpentry", ("construction", "painting"), "Guadalupe", "480.00", True, "Custom kitchen cabinetry, solid wood door hanging, and modular closet assembly."),
    ("sp_ferdinand", "Ferdinand", "Lim", "aircon-hvac", ("electrical",), "Banilad", "520.00", True, "Inverter split-type aircon chemical wash, freon top-up, and dedicated AC circuit checks."),
    ("sp_alvin", "Alvin", "Serrano", "aircon-hvac", ("electrical", "plumbing"), "Kasambagan", "500.00", True, "Window and split AC maintenance, drain line unclogging, and commercial chiller repair."),
    ("sp_marites", "Marites", "Solis", "housekeeping", ("event-staff",), "Lahug", "340.00", True, "Detailed condo deep cleaning, move-in/move-out sanitation, and post-renovation cleanup."),
    ("sp_jennifer", "Jennifer", "Cruz", "housekeeping", ("cashier",), "Banilad", "350.00", True, "Airbnb turnaround specialist, linen care, and residential housekeeping across North Cebu."),
    ("sp_ronald", "Ronald", "Tejada", "painting", ("construction", "carpentry"), "Labangon", "440.00", True, "Interior accent walls, exterior elastomeric waterproofing, and ceiling skim coating."),
    ("sp_bobby", "Bobby", "Navarro", "delivery-logistics", ("construction",), "Mambaling", "390.00", True, "Lipat-bahay crew lead, heavy appliance hauling, and warehouse stock loading."),
    ("sp_kristine", "Kristine", "Romero", "event-staff", ("cashier",), "Luz", "370.00", True, "Corporate event registration, banquet ushering, and weekend bazaar cashier support."),
    ("sp_jomar", "Jomar", "Dela Pena", "security-guard", ("construction",), "Punta Princesa", "400.00", True, "Licensed site security guard for active construction sites and residential compounds."),
    ("sp_leah", "Leah", "Vargas", "cashier", ("it-troubleshooting",), "Capitol Site", "380.00", True, "POS cashier comfortable with tablet POS systems, receipt printers, and inventory logs."),
)

EXTRA_MULTI_JOBS: tuple[tuple, ...] = (
    # (client_username, cat_slug, title, description, workforce, barangay, address, lat, lng, is_locked)
    ("client_miguel", "construction", "Perimeter Fence CHB Masonry & Plastering", "Build 12-meter hollow block perimeter extension with smooth cement plaster finish.", 4, "Banilad", "Sto. Nino Village, Brgy. Banilad", "10.346500", "123.913200", False),
    ("client_andrea", "cashier", "Weekend Pop-Up Coffee Booth POS Cashier (2 Days)", "Need friendly, accurate POS cashier for Saturday-Sunday coffee pop-up near IT Park.", 2, "Apas", "Central Bloc Plaza, Cebu IT Park, Brgy. Apas", "10.330900", "123.905600", False),
    ("client_rafael", "security-guard", "Night-Shift Compound Gate Security Guard (7 Days)", "Licensed security guard needed for 8PM–6AM residential compound gate duty and logbook.", 2, "Guadalupe", "V. Rama Ave., Brgy. Guadalupe", "10.320800", "123.882100", False),
    ("client_bianca", "aircon-hvac", "3 Split-Type Inverter Aircon General Cleaning", "Full coil wash, drain flushing, and pressure check for 3 condo split-type units.", 2, "Kamputhaw", "Cebu Business Park, Brgy. Kamputhaw", "10.317400", "123.905200", False),
    ("client_demo", "carpentry", "Custom Under-Stairs Storage Cabinet & Door Locks", "Fabricate laminated plywood under-stairs cabinet and replace 2 bedroom mortise locks.", 2, "Lahug", "Wilson St., Brgy. Lahug", "10.327200", "123.896200", False),
    ("client_bianca", "housekeeping", "Post-Renovation Deep Condo Cleaning (85 sqm)", "Remove fine drywall dust, clean glass balconies, and sanitize kitchen and 2 bathrooms.", 3, "Luz", "Mindanao Ave., Brgy. Luz", "10.323100", "123.906900", False),
    ("client_miguel", "painting", "2-Storey Exterior Elastomeric Repainting", "Pressure wash exterior walls, patch hairline cracks, and apply 2 coats weatherproof paint.", 3, "Talamban", "Silver Hills, Brgy. Talamban", "10.362100", "123.917500", False),
    ("client_andrea", "delivery-logistics", "Cafe Bakery Equipment Hauling (Mabolo to Lahug)", "Need 3 strong helpers to load and unload commercial oven and display chiller.", 3, "Mabolo", "Pope John Paul II Ave., Brgy. Mabolo", "10.321800", "123.910400", False),
    ("client_demo", "event-staff", "Family Anniversary Dinner Servers & Setup Crew", "Need 4 uniformed event staff for table setup, buffet assistance, and post-event pack-up.", 4, "Capitol Site", "Escario St., Brgy. Capitol Site", "10.316400", "123.893800", False),
    ("client_paolo", "construction", "Kitchen Countertop Ceramic Tile Replacement", "Remove chipped countertop tiles and install new 60x60 porcelain slabs with epoxy grout.", 2, "Labangon", "A. Lopez St., Brgy. Labangon", "10.304100", "123.883100", False),
    ("client_rafael", "security-guard", "Retail Store Grand Opening Entrance Security", "2 licensed guards for customer queue management and parking area monitoring.", 2, "Sambag II", "Jones Ave. / Osmena Blvd., Brgy. Sambag II", "10.307900", "123.891400", False),
    ("client_andrea", "cashier", "Bakery Morning Shift Relief Cashier", "Handle morning checkout rush (6AM–2PM) and end-of-shift POS Z-reading.", 1, "Kasambagan", "F. Cabahug St., Brgy. Kasambagan", "10.326600", "123.910200", False),
)

SHOWCASE_PROVIDERS: tuple[dict, ...] = (
    ("sp_arthur", "Arthur", "Del Rosario", "plumbing", "Banilad", "460.00", True, "Residential water heater, booster pump, and PVC main line specialist in Banilad and Talamban."),
    ("sp_grace", "Grace", "Alcantara", "electrical", "Lahug", "520.00", True, "Licensed electrical technician for condo panel inspection, GFCI outlets, and chandelier installation."),
    ("sp_kevin", "Kevin", "Tiu", "it-troubleshooting", "Mabolo", "490.00", True, "Fiber router optimization, CCTV NVR setup, and dual-band mesh Wi-Fi for Cebu City homes."),
    ("sp_noel", "Noel", "Bacus", "plumbing", "Guadalupe", "430.00", True, "Emergency leak detection, bathroom fixture retrofits, and kitchen grease trap servicing."),
    ("sp_maricel", "Maricel", "Ocampo", "electrical", "Capitol Site", "510.00", True, "Aircon dedicated circuits, voltage stabilizer wiring, and LED ceiling retrofits."),
    ("sp_jerome", "Jerome", "Pineda", "it-troubleshooting", "Kamputhaw", "470.00", True, "Work-from-home network cabling, NAS backup setup, and Mac/Windows workstation repair."),
    ("sp_roberto", "Roberto", "Gomez", "plumbing", "Kasambagan", "440.00", True, "High-pressure drain jetting, toilet cistern replacement, and overhead tank float valves."),
    ("sp_liza", "Liza", "Fernandez", "electrical", "Apas", "500.00", True, "Smart switch installation, breaker box labeling, and grounding fault diagnostics."),
    ("sp_bryan", "Bryan", "Salazar", "it-troubleshooting", "Talamban", "450.00", True, "Gaming/office PC assembly, SSD cloning, thermal repasting, and LAN switch cabling."),
    ("sp_eduardo", "Eduardo", "Villar", "plumbing", "Labangon", "410.00", True, "Affordable residential pipe soldering, faucet replacement, and shower mixer installs."),
    ("sp_tessa", "Tessa", "Dizon", "electrical", "Luz", "530.00", True, "Commercial and townhouse lighting design, surge protection, and sub-meter wiring."),
    ("sp_miguel", "Miguel", "Chua", "it-troubleshooting", "Banilad", "540.00", True, "Enterprise-grade Ubiquiti/Omada home Wi-Fi, VPN routers, and fiber failover configuration."),
    ("sp_arnel", "Arnel", "Cortes", "plumbing", "Punta Princesa", "420.00", True, "Under-slab leak repair, septic vent clearing, and outdoor garden tap installations."),
    ("sp_joyce", "Joyce", "Mercado", "electrical", "Tisa", "480.00", True, "Circuit breaker upgrades, kitchen range hood wiring, and outdoor perimeter floodlights."),
    ("sp_dennis", "Dennis", "Ramos", "it-troubleshooting", "Basak Pardo", "440.00", True, "Laptop hinge/screen replacement, printer sharing, and malware cleanup across South Cebu."),
    ("sp_victor", "Victor", "Sison", "plumbing", "Sambag II", "450.00", True, "Apartment riser pipe maintenance, shower heater hookups, and sink trap replacements."),
    ("sp_sheila", "Sheila", "Nunez", "electrical", "Cogon Ramos", "515.00", True, "Emergency power trip restoration, outlet earthing, and generator transfer switch setup."),
    ("sp_carlo", "Carlo", "Abad", "it-troubleshooting", "Capitol Site", "495.00", True, "Smart TV networking, structured Cat6 wiring, and home office VoIP/router setup."),
    ("sp_joel", "Joel", "Magbanua", "plumbing", "Hipodromo", "430.00", True, "Condo kitchen sink repiping, bidet installations, and water pressure balancing."),
    ("sp_nina", "Nina", "Velasco", "electrical", "Carreta", "490.00", True, "Track lighting, inverter aircon outlets, and residential electrical safety audits."),
    ("sp_mark", "Mark", "Escalante", "it-troubleshooting", "Lahug", "520.00", True, "IT Park condo fiber troubleshooting, dual-ISP load balancing, and laptop data recovery."),
    ("sp_ralph", "Ralph", "Sarmiento", "plumbing", "Busay", "480.00", False, "Hillside booster pump repair, rainwater tank piping, and pressure vessel calibration."),
    ("sp_patricia", "Patricia", "Uy", "electrical", "Santo Nino", "505.00", False, "Heritage shophouse rewiring, breaker replacement, and signage lighting maintenance."),
    ("sp_gino", "Gino", "Tan", "it-troubleshooting", "Mambaling", "455.00", False, "Home Wi-Fi extender optimization, desktop troubleshooting, and router security hardening."),
)

SHOWCASE_CLIENTS: tuple[dict, ...] = (
    ("client_miguel", "Miguel", "Aboitiz", "Banilad", True, "Homeowner in Banilad managing residential maintenance and solar/electrical upgrades."),
    ("client_andrea", "Andrea", "Go", "Mabolo", True, "Small cafe and residence owner near F. Cabahug St., Mabolo."),
    ("client_rafael", "Rafael", "Cebuano", "Guadalupe", True, "Property caretaker for a 4-unit townhouse compound in Guadalupe."),
    ("client_bianca", "Bianca", "Sy", "Kamputhaw", True, "Condo unit owner near Cebu Business Park looking for verified specialists."),
    ("client_paolo", "Paolo", "Villamor", "Labangon", False, "New Cebu City homeowner recently registered and awaiting client verification."),
)

SHOWCASE_JOBS: tuple[tuple, ...] = (
    # (client_username, cat_slug, title, description, workforce, barangay, address, lat, lng, is_locked)
    ("client_miguel", "electrical", "Whole-House Surge Protector & Panel Labeling", "Install main surge arrestor and relabel 18 residential circuits in Maria Luisa subdivision.", 2, "Banilad", "Paseo Annabelle, Maria Luisa, Brgy. Banilad", "10.348100", "123.911800", False),
    ("client_miguel", "plumbing", "Overhead Water Tank Float Valve & Booster Pump", "Booster pump cycles continuously; need float valve replacement and pressure tank air charge.", 1, "Banilad", "Gov. M. Cuenco Ave., Brgy. Banilad", "10.343200", "123.915800", False),
    ("client_andrea", "plumbing", "Cafe Espresso Bar Water Filter & Drain Line", "Install triple-stage under-counter water filtration and clear slow floor drain.", 2, "Mabolo", "President Quirino St., Brgy. Mabolo", "10.322400", "123.912900", False),
    ("client_andrea", "electrical", "Outdoor Patio String Lights & Weatherproof Outlets", "Run 2 weatherproof GFCI outlets and mount warm LED patio lighting for courtyard.", 2, "Mabolo", "Tres Borces Padres St., Brgy. Mabolo", "10.324800", "123.915400", False),
    ("client_andrea", "it-troubleshooting", "POS Wi-Fi VLAN & Guest Network Isolation", "Separate cafe guest Wi-Fi from POS terminals and mount ceiling access point.", 1, "Mabolo", "F. Cabahug St., near Sykes, Brgy. Mabolo", "10.320900", "123.916700", False),
    ("client_rafael", "plumbing", "4-Unit Townhouse Main Gate Pipe Leak Repair", "Sub-meter manifold near compound gate is weeping; need copper-to-PPR repiping.", 3, "Guadalupe", "M. Velez St., Brgy. Guadalupe", "10.318900", "123.883400", False),
    ("client_rafael", "electrical", "Townhouse Driveway Motion Floodlights (4 Units)", "Mount and wire 4 dusk-to-dawn LED security floodlights along compound driveway.", 2, "Guadalupe", "R. Duterte St., Brgy. Guadalupe", "10.324100", "123.878900", False),
    ("client_bianca", "it-troubleshooting", "Condo Fiber Bridge Mode & Dual-Band Mesh Setup", "Eliminate bedroom Wi-Fi dead spots in 2BR condo near Ayala Center Cebu.", 1, "Kamputhaw", "Cardinal Rosales Ave., Cebu Business Park, Brgy. Kamputhaw", "10.318200", "123.904600", False),
    ("client_bianca", "plumbing", "Master Bath Rain Shower Mixer & Bidet Install", "Replace concealed shower mixer cartridge and install stainless bidet spray.", 1, "Kamputhaw", "Archbishop Reyes Ave., Brgy. Kamputhaw", "10.321100", "123.901900", False),
    ("client_demo", "it-troubleshooting", "IT Park Studio Office Cat6 Cabling & Switch", "Pull 4 neat Cat6 runs from fiber modem to workstation desks with wall jacks.", 2, "Apas", "W. Geonzon St., Cebu IT Park, Brgy. Apas", "10.331500", "123.906800", False),
    ("client_demo", "electrical", "Dedicated 2HP Inverter Aircon Outlet & Breaker", "Add dedicated 20A breaker and surface conduit run for living room split-type AC.", 1, "Lahug", "Gorordo Ave., near JY Square, Brgy. Lahug", "10.328900", "123.897500", False),
    ("client_demo", "plumbing", "Laundry Area Standpipe & Washer Drain Hookup", "Install new washing machine supply tee and elevated P-trap drain line.", 1, "Kasambagan", "J. Panis St., Brgy. Kasambagan", "10.328400", "123.910800", False),
    ("client_miguel", "it-troubleshooting", "Home CCTV 8-Channel NVR & Mobile App Setup", "Configure PoE switch, tidy NVR rack, and set up secure remote phone viewing.", 2, "Talamban", "Nasipit Road, Brgy. Talamban", "10.359400", "123.916200", False),
    ("client_miguel", "electrical", "Garage EV-Ready 32A Outlet & Grounding Rod", "Inspect main feeder capacity and install dedicated 32A weatherproof socket.", 2, "Talamban", "Sunny Hills, Brgy. Talamban", "10.365800", "123.918900", False),
    ("client_rafael", "plumbing", "Kitchen Grease Trap Replacement & Sink Unclog", "Replace rusted grease trap under double sink and snake outflow line.", 2, "Labangon", "Katipunan St., Brgy. Labangon", "10.302900", "123.881600", False),
    ("client_paolo", "electrical", "Bedroom Ceiling Fan Mounting & Dimmer Switch", "Install 3 ceiling fans with independent wall speed regulators in new home.", 1, "Labangon", "Tres de Abril St., Brgy. Labangon", "10.300400", "123.884200", False),
    ("client_paolo", "plumbing", "Toilet Wax Ring Seal & Cistern Flush Repair", "Fix slow tank refill and reseal base of ground-floor water closet.", 1, "Punta Princesa", "F. Llamas St., Brgy. Punta Princesa", "10.296900", "123.875800", False),
    ("client_rafael", "it-troubleshooting", "Small Clinic 4-PC Network & Shared Laser Printer", "Fix intermittent LAN drops and configure shared network printer across 4 desks.", 1, "Capitol Site", "Osmena Blvd., near Fuente, Brgy. Capitol Site", "10.312800", "123.892600", False),
    ("client_bianca", "electrical", "Dining Room Chandelier & Track Light Wiring", "Reinforce ceiling junction box and wire dimmable dining chandelier.", 2, "Luz", "Archbishop Reyes Ave., Brgy. Luz", "10.324900", "123.908100", False),
    ("client_andrea", "plumbing", "2nd Floor Bathroom Shower Heater & Angle Valves", "Replace 3 corroded angle valves and mount instant multipoint water heater.", 1, "Hipodromo", "M.J. Cuenco Ave., Brgy. Hipodromo", "10.314100", "123.908600", False),
    ("client_paolo", "it-troubleshooting", "Home Fiber Modem Relocation & Mesh Node Mount", "Relocate fiber ONT to central hallway and mount 2 mesh satellites.", 1, "Tisa", "F. Llamas St., Brgy. Tisa", "10.299800", "123.873200", False),
    ("client_bianca", "electrical", "Office Pantry Microwave Circuit (Locked Pending Permit)", "Waiting on building admin work permit before opening for provider requests.", 1, "Santo Nino", "Magallanes St., Brgy. Santo Nino", "10.294200", "123.901900", True),
)


class Command(BaseCommand):
    """Populate rich Cebu City Service Providers, Clients, Map Jobs, Requests, and Reviews."""

    help = "Idempotently seed 24+ additional Cebu City Service Providers and 22+ map jobs into the active DB."

    def handle(self, *args, **options) -> None:
        categories = {cat.slug: cat for cat in ensure_default_categories()}
        for spec in EXTENDED_SPECIALTIES:
            cat, _ = ServiceCategory.objects.update_or_create(
                slug=spec["slug"],
                defaults={
                    "name": spec["name"],
                    "icon": spec["icon"],
                    "description": spec["description"],
                },
            )
            categories[cat.slug] = cat

        # 1. Seed 24 additional Service Providers
        providers_by_username: dict[str, CustomUser] = {}
        for username, first, last, cat_slug, brgy, rate, is_verified, bio in SHOWCASE_PROVIDERS:
            user, _ = CustomUser.objects.update_or_create(
                username=username,
                defaults={
                    "email": f"{username}@toolup.cebu.ph",
                    "first_name": first,
                    "last_name": last,
                    "role": CustomUser.Role.TECHNICIAN,
                    "barangay": brgy,
                    "bio": bio,
                    "is_verified": is_verified,
                    "is_active": True,
                },
            )
            user.set_password(DEMO_PASSWORD)
            user.save()
            providers_by_username[username] = user

            profile, _ = TechnicianProfile.objects.update_or_create(
                user=user,
                defaults={
                    "category": categories[cat_slug],
                    "barangay": brgy,
                    "bio": bio,
                    "hourly_rate": Decimal(rate),
                    "is_accepting_bookings": True,
                    "is_verified": is_verified,
                },
            )
            for doc_type in VerificationDocument.DocumentType.values:
                VerificationDocument.objects.update_or_create(
                    technician=profile,
                    document_type=doc_type,
                    defaults={
                        "user": user,
                        "file_path": f"verification_docs/{username}_{doc_type.lower()}.pdf",
                        "status": (
                            VerificationDocument.Status.APPROVED
                            if is_verified
                            else VerificationDocument.Status.PENDING
                        ),
                        "rejection_reason": "",
                    },
                )

        # 2. Seed 5 additional Clients
        clients_by_username: dict[str, CustomUser] = {}
        existing_demo_client = CustomUser.objects.filter(username="client_demo").first()
        if existing_demo_client:
            clients_by_username["client_demo"] = existing_demo_client

        for username, first, last, brgy, is_verified, bio in SHOWCASE_CLIENTS:
            c_user, _ = CustomUser.objects.update_or_create(
                username=username,
                defaults={
                    "email": f"{username}@toolup.cebu.ph",
                    "first_name": first,
                    "last_name": last,
                    "role": CustomUser.Role.CLIENT,
                    "barangay": brgy,
                    "bio": bio,
                    "is_verified": is_verified,
                    "is_active": True,
                },
            )
            c_user.set_password(DEMO_PASSWORD)
            c_user.save()
            clients_by_username[username] = c_user

            for doc_type in (
                VerificationDocument.DocumentType.GOVERNMENT_ID,
                VerificationDocument.DocumentType.BARANGAY_CLEARANCE,
            ):
                VerificationDocument.objects.update_or_create(
                    user=c_user,
                    technician=None,
                    document_type=doc_type,
                    defaults={
                        "file_path": f"verification_docs/{username}_{doc_type.lower()}.png",
                        "status": (
                            VerificationDocument.Status.APPROVED
                            if is_verified
                            else VerificationDocument.Status.PENDING
                        ),
                        "rejection_reason": "",
                    },
                )

        # 3. Seed 22 Cebu City Map Jobs (idempotent by client + title)
        created_jobs: list[JobPost] = []
        for (
            client_uname,
            cat_slug,
            title,
            desc,
            workforce,
            brgy,
            address,
            lat,
            lng,
            is_locked,
        ) in SHOWCASE_JOBS:
            c_user = clients_by_username.get(client_uname) or existing_demo_client
            if c_user is None:
                continue
            lat_f, lng_f = (
                (Decimal(lat), Decimal(lng))
                if lat and lng
                else tuple(Decimal(f"{v:.6f}") for v in get_barangay_coords(brgy))
            )
            job, _ = JobPost.objects.update_or_create(
                client=c_user,
                title=title,
                defaults={
                    "category": categories[cat_slug],
                    "description": desc,
                    "workforce_needed": workforce,
                    "barangay": brgy,
                    "address": address,
                    "latitude": lat_f,
                    "longitude": lng_f,
                    "is_locked": is_locked,
                    "status": JobPost.Status.OPEN,
                },
            )
            created_jobs.append(job)

        # 4. Seed sample JobRequests & Mutual 5-Star Reviews so profiles have rich live ratings
        sample_pairs = (
            (0, "sp_grace", JobRequest.Status.COMPLETED, "Completed surge protector installation and circuit labeling cleanly.", 5, "Very thorough electrical work and neat breaker labeling!", 5, "Prompt, clear access to panel, and great communication."),
            (1, "sp_arthur", JobRequest.Status.APPROVED, "Bringing brass float valve and pressure gauge this afternoon.", None, "", None, ""),
            (2, "sp_noel", JobRequest.Status.COMPLETED, "Installed 3-stage filter and snaked cafe floor drain.", 5, "Fast, sanitary, and zero leaks under our espresso bar.", 5, "Friendly cafe owner and workspace was ready on arrival."),
            (3, "sp_maricel", JobRequest.Status.PENDING, "Available with 2-person crew and weatherproof GFCI boxes.", None, "", None, ""),
            (4, "sp_kevin", JobRequest.Status.COMPLETED, "Configured guest VLAN and mounted Omada ceiling AP.", 5, "POS network is rock solid now and guest Wi-Fi is isolated.", 5, "Clear requirements and quick testing on site."),
            (7, "sp_jerome", JobRequest.Status.COMPLETED, "Set up bridge mode and 2 mesh nodes in Kamputhaw condo.", 5, "Full 300Mbps signal in every bedroom now!", 5, "Very organized condo owner and easy building entry."),
            (9, "sp_mark", JobRequest.Status.PENDING, "Based right in Lahug — can bring Cat6 spool and keystone jacks.", None, "", None, ""),
            (10, "sp_liza", JobRequest.Status.APPROVED, "20A breaker and surface conduit ready for installation.", None, "", None, ""),
        )
        for job_idx, prov_uname, req_status, msg, c2p_rating, c2p_comment, p2c_rating, p2c_comment in sample_pairs:
            if job_idx >= len(created_jobs):
                continue
            job = created_jobs[job_idx]
            prov_user = providers_by_username.get(prov_uname)
            if prov_user is None:
                continue
            req, _ = JobRequest.objects.update_or_create(
                job=job,
                provider=prov_user,
                defaults={"message": msg, "status": req_status},
            )
            if req_status == JobRequest.Status.COMPLETED and c2p_rating:
                Review.objects.update_or_create(
                    job_request=req,
                    direction=Review.Direction.CLIENT_TO_PROVIDER,
                    defaults={
                        "reviewer": job.client,
                        "reviewee": prov_user,
                        "client": job.client,
                        "technician": getattr(prov_user, "technician_profile", None),
                        "rating": c2p_rating,
                        "comment": c2p_comment,
                    },
                )
            if req_status == JobRequest.Status.COMPLETED and p2c_rating:
                Review.objects.update_or_create(
                    job_request=req,
                    direction=Review.Direction.PROVIDER_TO_CLIENT,
                    defaults={
                        "reviewer": prov_user,
                        "reviewee": job.client,
                        "rating": p2c_rating,
                        "comment": p2c_comment,
                    },
                )

        # 5. Seed multi-specialty Service Providers (Construction, Cashier, Security Guard, etc.)
        for username, first, last, primary_slug, extra_slugs, brgy, rate, is_verified, bio in EXTRA_MULTI_PROVIDERS:
            user, _ = CustomUser.objects.update_or_create(
                username=username,
                defaults={
                    "email": f"{username}@toolup.cebu.ph",
                    "first_name": first,
                    "last_name": last,
                    "role": CustomUser.Role.TECHNICIAN,
                    "barangay": brgy,
                    "bio": bio,
                    "is_verified": is_verified,
                    "is_active": True,
                },
            )
            user.set_password(DEMO_PASSWORD)
            user.save()
            profile, _ = TechnicianProfile.objects.update_or_create(
                user=user,
                defaults={
                    "category": categories[primary_slug],
                    "barangay": brgy,
                    "bio": bio,
                    "hourly_rate": Decimal(rate),
                    "is_accepting_bookings": True,
                    "is_verified": is_verified,
                },
            )
            profile.specialties.set([categories[s] for s in extra_slugs if s in categories])
            for doc_type in VerificationDocument.DocumentType.values:
                VerificationDocument.objects.update_or_create(
                    technician=profile,
                    document_type=doc_type,
                    defaults={
                        "user": user,
                        "file_path": f"verification_docs/{username}_{doc_type.lower()}.pdf",
                        "status": (
                            VerificationDocument.Status.APPROVED
                            if is_verified
                            else VerificationDocument.Status.PENDING
                        ),
                        "rejection_reason": "",
                    },
                )

        # Assign realistic secondary specialties to tech_demo & existing demo providers
        demo_extra_map = {
            "tech_demo": ("construction", "aircon-hvac"),
            "tech_ramon": ("aircon-hvac", "construction"),
            "tech_clarisse": ("cashier",),
            "tech_dante": ("carpentry", "painting"),
            "tech_elena": ("aircon-hvac",),
        }
        for uname, slugs in demo_extra_map.items():
            prof = TechnicianProfile.objects.filter(user__username=uname).first()
            if prof is not None:
                prof.specialties.set([categories[s] for s in slugs if s in categories])

        # 6. Seed 12 additional Cebu City Map Jobs across the new specialties
        for (
            client_uname,
            cat_slug,
            title,
            desc,
            workforce,
            brgy,
            address,
            lat,
            lng,
            is_locked,
        ) in EXTRA_MULTI_JOBS:
            c_user = clients_by_username.get(client_uname) or existing_demo_client
            if c_user is None or cat_slug not in categories:
                continue
            JobPost.objects.update_or_create(
                client=c_user,
                title=title,
                defaults={
                    "category": categories[cat_slug],
                    "description": desc,
                    "workforce_needed": workforce,
                    "barangay": brgy,
                    "address": address,
                    "latitude": Decimal(lat),
                    "longitude": Decimal(lng),
                    "is_locked": is_locked,
                    "status": JobPost.Status.OPEN,
                },
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Showcase seed complete! Specialties: {ServiceCategory.objects.count()}, "
                f"Total Service Providers: {TechnicianProfile.objects.count()} "
                f"(Verified: {TechnicianProfile.objects.filter(is_verified=True).count()}), "
                f"Total Clients: {CustomUser.objects.filter(role=CustomUser.Role.CLIENT).count()}, "
                f"Total Cebu Map Jobs: {JobPost.objects.count()}, "
                f"Total Map Requests: {JobRequest.objects.count()}, "
                f"Total Reviews: {Review.objects.count()}."
            )
        )
