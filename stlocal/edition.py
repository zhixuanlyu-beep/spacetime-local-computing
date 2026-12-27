"""Second campaign. Earlier protocols and their exact evidence stay unchanged."""
from hashlib import sha256

from .evidence import parse
from .protocol import ROOT

IDS = {
    "M40": "11a5bbc3319b6a276cbb1cc3d1e304bb6b55f6cbf4dc613eb2285c2d8903d51f",
    "M39": "076b67f9ee8c20a9def207b9b3ffd16ba1ecee75ddaf28f4f95ad3d8aba6d47d",
    "M38": "1117a64c702ccfb45ef3ff88b6ac5525cc524b55d3d76c11879e5056ce3738b4",
    "M37": "47f9f55fd6b6173a53ec436344a2d76ece40d66c62b94e167356d4da756d5bca",
    "M36": "4b29f60db96d3ce41a031e7e175c73a36452ad2b0913e6a181cb6a9f27e576ac",
    "M35": "7670bfab095dc83f0c8c63288779491758e2a320d97a11e6e9c591afec790f61",
    "M34": "91ee195b15261fdd5cf5005228368620d354134ee835668380831ef9b46038cb",
    "M33": "f4a0049265e0728fd425d4c1ed7b675ce37428b7e1929da0a620d057b45ca57a",
    "M32": "b1079fb950ffec62ca511d774ce6070d81aa75bddfd4187a52bf6d497b8da156",
    "M31": "c280d991ebe2a51cfa4e52625854ed6ce3d96b22513cb9ed78cbace2ab4c8f13",
    "M30": "8780ccaa7ca69599b0e1f04b6ab5bd66140e9db46b25d7364497df1d1511e541",
    "M29": "87f69b2a97455d050a608a5f2e68e64c9d35d362d3bb1b95b0db8527073f60aa",
    "M28": "1a50ffb22d39499e1e7a2ddcfafbc69b54a71595d8d6595c0778aae83287265c",
    "M27": "4420fed8b456c4e0fa0564083b5f5130df99fa3ef11b86a80ae88e529e68f043",
    "M26": "77686a11e3529c8b0e6c5d974b539550abee3310f463b1f18b514d42a656b769",
    "M25": "680249df9132d6e1bf2089ee7d67cea6996df9a35cfa85829b78c85b96f235a8",
    "M24": "64f72e04300bee772e8cd761c7c0a56e29410fb9d9aeef7bc76939d22183f996",
    "M23": "5548f6f3b885000a51fda2d115050b44961fa58a7fd7fc21551adf3bd5c60bc5",
    "M22": "cf9cc1568762c1afd563d1a4756608fd2c97cda9afcaf5ad3175c7ab8d64eb91",
    "M21": "9c0ec5c80ab7b2eb7ca9ebbd676a4ace955f4caa72c21ea2612a9b5b389674bd",
    "M20": "42d46dbd03f974f0001de5ac43c5de07e45ebbbb34450bb3adb6cbd602251c42",
    "M19": "06c6c40f4d0e49367324745dd28e22cad3b1bf3401d003e2611fefa9f20c7b33",
    "M18": "1c8f9dd63efb3f061d54522478c5fdc00ab9fd368a064b3296276ce29a2053a8",
    "M17": "bb919e2678b943730e2dbe95592187b176cd761c68aaadc5387465101a79e8ec",
    "M16": "38abc33f6c6f18e3e8c3ec710178859a351cf16a7cc6b82e1d951d5d292f1861",
    "M15": "fd1d86516a96d4ebd210616ca4cfbea0e6d03b779d1e0a8515879683b10019ab",
    "M14": "d284a50b190214e2a6323d4e2d85ba75085a34f888c11ceaf542bfa4f9d8aaed",
    "M13": "0be302888ef9e2e13e5eba50cded3f8a268f007479318d5547ccb7c33cb238b7",
    "M12": "355155a0dd9809c8da85926ef19e3338a55335ef270fd59e8eb3b920aee03505",
    "M11": "e8926b0d69753b9cc864e41cd844122fb2cd952b47ab9998a223f4a82b398c66",
    "M10": "0ea6fdfb2076359901a7558c3b4563ff3f1ac686be98f3eb619b6433a094968c",
    "M9": "b3b3c030db03584681ae7e0205027a7e21863949084064e314e4883d1e2b3d86",
}


def spec(stage):
    data = (ROOT / "experiments" / f"{stage.lower()}.json").read_bytes()
    if sha256(data).hexdigest() != IDS[stage]:
        raise ValueError(f"changed preregistration: {stage}")
    obj = parse(data)
    if obj["stage"] != stage:
        raise ValueError("mismatched preregistration")
    return obj
