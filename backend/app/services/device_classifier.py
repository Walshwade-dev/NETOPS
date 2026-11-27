def classify_device(
    hostname: str | None = None,
    vendor: str | None = None,
    mac_address: str | None = None,
    notes: str | None = None,
) -> str:
    """
    Classify a network device using hostname, vendor,
    MAC address, and service/banner notes information.

    Classification order:
        1. Local machine
        2. CCTV / surveillance
        3. Printer
        4. Known MAC/OUI rule (printers, cameras, workstations)
        5. Computer
        6. Unknown

    Returns:
        computer
        cctv
        printer
        unknown
    """

    hostname_text = (hostname or "").lower().strip()
    vendor_text = (vendor or "").lower().strip()
    mac_text = (mac_address or "").upper().strip()
    notes_text = (notes or "").lower().strip()

    text = f"{hostname_text} {vendor_text} {notes_text}"

    # ---------------------------------------------------------
    # Local Machine
    # ---------------------------------------------------------

    local_machine_keywords = [
        "local machine",
        "localhost",
        "netops sensor host",
    ]

    if any(keyword in text for keyword in local_machine_keywords):
        return "computer"

    # ---------------------------------------------------------
    # Known MAC/OUI Rules for Dedicated Appliances (Printers & CCTV)
    # ---------------------------------------------------------
    appliance_mac_prefixes = {
        # Kyocera Document Solutions Printers
        "00:17:C8": "printer",
        "D4:F0:C9": "printer",
        "00:C0:EE": "printer",
        # Hikvision & Vivotek IP CCTV Cameras
        "04:03:12": "cctv",
        "3C:1B:F8": "cctv",
        "E8:A0:ED": "cctv",
        "DC:07:F8": "cctv",
        "FC:9F:FD": "cctv",
        "58:50:ED": "cctv",
        "00:02:D1": "cctv",
        "44:19:B6": "cctv",
        "C0:56:E3": "cctv",
        "BC:AD:28": "cctv",
        "4C:BD:8F": "cctv",
        "28:57:BE": "cctv",
        "3C:EF:8C": "cctv",
    }

    mac_prefix = mac_text[:8]
    if mac_prefix in appliance_mac_prefixes:
        return appliance_mac_prefixes[mac_prefix]

    # ---------------------------------------------------------
    # CCTV / Surveillance
    # ---------------------------------------------------------

    cctv_keywords = [
        "hikvision",
        "dahua",
        "vivotek",
        "axis communications",
        "hanwha",
        "uniview",
        "network-camera",
        "camera",
        "cctv",
        "surveillance",
        "nvr",
        "dvr",
        "ipcam",
        "ip camera",
        "554/rtsp",
        "rtsp-stream",
    ]

    if any(keyword in text for keyword in cctv_keywords):
        return "cctv"

    # ---------------------------------------------------------
    # Printers
    # ---------------------------------------------------------

    printer_keywords = [
        "printer",
        "print",
        "laserjet",
        "deskjet",
        "officejet",
        "hewlett-packard",
        "hp inc",
        "canon",
        "epson",
        "brother",
        "lexmark",
        "xerox",
        "ricoh",
        "kyocera",
        "ecosys",
        "taskalfa",
        "km-mfp",
        "konica minolta",
        "9100/jetdirect",
        "631/ipp",
        "515/lpd",
    ]

    if any(keyword in text for keyword in printer_keywords):
        return "printer"

    # ---------------------------------------------------------
    # Computers & Servers
    # ---------------------------------------------------------

    computer_keywords = [
        "windows",
        "microsoft",
        "hyper-v",
        "desktop",
        "laptop",
        "workstation",
        "computer",
        "pc",
        "proliant",
        "dl380",
        "hpe server",
        "hewlett packard enterprise",
        "elitegroup",
        "ubuntu",
        "debian",
        "linux",
        "fedora",
        "centos",
        "red hat",
        "dell",
        "lenovo",
        "asus",
        "acer",
        "apple",
        "macbook",
        "imac",
        "intel",
        "amd",
        "3389/rdp",
    ]

    if any(keyword in text for keyword in computer_keywords):
        return "computer"

    # ---------------------------------------------------------
    # Known MAC/OUI Rules for Workstations & Virtual Machines
    # ---------------------------------------------------------

    known_mac_prefixes = {
        "1C:69:7A": "computer",
        "D4:F5:EF": "computer",
        "00:15:5D": "computer",
        "74:FE:CE": "computer",
        "88:AE:DD": "computer",
        "E8:6A:64": "computer",
        "4C:D5:77": "computer",
    }

    if mac_prefix in known_mac_prefixes:
        return known_mac_prefixes[mac_prefix]

    # ---------------------------------------------------------
    # Unknown
    # ---------------------------------------------------------

    return "unknown"
