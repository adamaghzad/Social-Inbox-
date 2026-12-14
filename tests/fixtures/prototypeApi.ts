/* mockApi — la forme exacte d'une vraie API (remplaçable par des appels HTTP). */
import type { Message, Category, Candidate, SpamRow, HardRule } from "../../lib/types";

type Loose = Record<string, any>;
export const mockApi = {

  /* ---------------------------------------------------------------- messages */
  messages: [
    {
      id: "m1", sender: "Nadia Benali", contact: "+212 6 •• •• 45 87", channel: "whatsapp",
      time: "09:12", order: "CMD-84921", status: "À valider",
      preview: "Bonjour, mon colis est arrivé endommagé, le vase à l'intérieur est cassé. Je demande un remboursement.",
      text: "Bonjour, mon colis (CMD-84921) est arrivé ce matin avec un emballage déchiré. Le vase à l'intérieur est cassé en morceaux. J'ai pris des photos. Je souhaite un remboursement, merci de régler cela rapidement.",
      category: "Réclamation", risk: "Élevé", riskScore: 72,
      tags: [{ label: "Réclamation", score: 91 }, { label: "Dommage colis", score: 78 }],
      analysis: {
        reasons: ["Dommage matériel annoncé", "Demande de remboursement", "Preuve photo fournie"],
        commitments: ["remboursement sous 5 jours"],
        sla: { target: "1 h", remaining: "reste 38 min", pct: 63 },
        required: "Validation requise : agent expérimenté"
      },
      draft: {
        confidence: 82,
        text: "Bonjour Nadia, nous sommes sincèrement désolés du désagrément. Votre colis CMD-84921 ayant été réceptionné endommagé, nous ouvrons une réclamation et procédons au remboursement sous 5 jours ouvrés. Merci de conserver l'emballage pour le transporteur.",
        alt: "Bonjour Nadia, nous vous présentons nos excuses. Le colis CMD-84921 est bien arrivé endommagé : une réclamation est ouverte et un remboursement sous 5 jours ouvrés vous sera effectué. Nous restons à votre écoute.",
        sources: ["Politique de remboursement — v2.1", "FAQ livraison §4", "Commande CMD-84921"]
      },
      attachments: [
        { type: "photo", name: "photo_colis_endommage.jpg", meta: "1,2 Mo · 1600 × 1200" },
        { type: "pdf", name: "bon_livraison_CMD-84921.pdf", meta: "240 Ko · 1 page",
          extracted: "Bon de livraison CMD-84921 — colis réceptionné le 09/12 à 08 h 47, emballage extérieur déchiré, mention manuscrite « cassé »." }
      ],
      outgoing: []
    },
    {
      id: "m2", sender: "Cabinet Lahlou & Associés", contact: "contact@lahlou-avocats.ma", channel: "email",
      time: "08:47", order: "Réf. LA-2026-118", status: "À valider",
      preview: "Mise en demeure — dossier réf. LA-2026-118. Nous vous mettons en demeure de procéder au remboursement sous 48 heures.",
      text: "Bonjour,\n\nNous représentons M. Rachid Tazi concernant la commande CMD-81204. Malgré deux relances, aucune solution n'a été proposée. Nous vous mettons en demeure de procéder au remboursement intégral sous 48 heures, à défaut de quoi une action judiciaire sera engagée.\n\nVeuillez agréer, Madame, Monsieur, l'expression de nos salutations distinguées.",
      category: "Réclamation", risk: "Critique", riskScore: 94,
      tags: [{ label: "Contentieux", score: 96 }, { label: "Mise en demeure", score: 93 }],
      analysis: {
        reasons: ["Mention « mise en demeure »", "Cabinet d'avocats identifié", "Menace de procédure judiciaire"],
        commitments: ["réponse sous 48 h"],
        sla: { target: "15 min", remaining: "reste 9 min", pct: 60 },
        required: "Validation requise : manager + 2e approbateur distinct"
      },
      draft: {
        confidence: 64,
        text: "Maître, nous accusons bonne réception de votre mise en demeure relative au dossier LA-2026-118. Le service juridique a été saisi ; nous vous répondrons sous 48 heures. Veuillez agréer, Maître, l'expression de nos salutations distinguées.",
        alt: "Maître, votre mise en demeure du jour nous est parvenue. Le dossier LA-2026-118 a été transmis à notre direction juridique, qui vous adressera une réponse sous 48 heures. Nos salutations distinguées.",
        sources: ["Procédure contentieux — v1.3", "Dossier LA-2026-118"]
      },
      attachments: [
        { type: "pdf", name: "mise_en_demeure_LA-2026-118.pdf", meta: "180 Ko · 2 pages",
          extracted: "Mise en demeure — réf. LA-2026-118 — remboursement intégral sous 48 heures, à défaut d'action judiciaire." }
      ],
      outgoing: []
    },
    {
      id: "m3", sender: "Youssef El Amrani", contact: "y.elamrani@gmail.com", channel: "email",
      time: "08:21", order: "CMD-84755", status: "À valider",
      preview: "Bonjour, pourriez-vous m'envoyer la facture détaillée de ma commande de novembre ? Mon comptable en a besoin avant vendredi.",
      text: "Bonjour,\n\nPourriez-vous m'envoyer la facture détaillée de ma commande de novembre (CMD-84755) ? Mon comptable en a besoin avant vendredi, merci d'avance.\n\nCordialement,\nY. El Amrani",
      category: "Facture", risk: "Moyen", riskScore: 48,
      tags: [{ label: "Facture", score: 94 }],
      analysis: {
        reasons: ["Demande de facture", "Aucune donnée bancaire sensible"],
        commitments: [],
        sla: { target: "4 h", remaining: "reste 2 h 12", pct: 55 },
        required: "Validation requise : un agent"
      },
      draft: {
        confidence: 91,
        text: "Bonjour M. El Amrani, la facture détaillée de votre commande CMD-84755 (facture FA-2026-1142, montant 3 480 MAD) est disponible et vous est adressée en copie. Bonne réception.",
        alt: "Bonjour M. El Amrani, findez ci-joint la facture FA-2026-1142 correspondant à votre commande CMD-84755. Nous restons à votre disposition pour toute précision.",
        sources: ["Facture FA-2026-1142", "Commande CMD-84755"]
      },
      attachments: [],
      outgoing: []
    },
    {
      id: "m4", sender: "Claire Dubois", contact: "@claire_dubois", channel: "telegram",
      time: "08:05", order: null, status: "À valider",
      preview: "Bonjour ! Vos horaires samedi, c'est bien de 9 h à 18 h ? Merci d'avance 😊",
      text: "Bonjour ! Vos horaires samedi, c'est bien de 9 h à 18 h ? Merci d'avance 😊",
      category: "Question", risk: "Faible", riskScore: 12,
      tags: [{ label: "Question", score: 97 }],
      analysis: {
        reasons: ["Question documentée", "Aucune donnée sensible"],
        commitments: [],
        sla: { target: "24 h", remaining: "reste 21 h", pct: 88 },
        required: "Validation optionnelle (politique Faible)"
      },
      draft: {
        confidence: 96,
        text: "Bonjour Claire, oui — nous sommes ouverts le samedi de 9 h à 18 h, et le dimanche de 10 h à 14 h. Au plaisir de vous accueillir !",
        alt: "Bonjour Claire, c'est bien noté : samedi de 9 h à 18 h, dimanche de 10 h à 14 h. À très vite !",
        sources: ["FAQ horaires d'ouverture"]
      },
      attachments: [],
      outgoing: []
    },
    {
      id: "m5", sender: "Karim Ouazzani", contact: "Page Atlas Maroc", channel: "facebook",
      time: "07:52", order: null, status: "À valider",
      preview: "Bonjour, je souhaiterais un devis pour 30 unités du modèle Atlas, livraison à Casablanca.",
      text: "Bonjour, je souhaiterais un devis pour 30 unités du modèle Atlas, livraison à Casablanca. Pouvez-vous m'indiquer les options disponibles ?",
      category: "Vente", risk: "Moyen", riskScore: 41,
      tags: [{ label: "Vente", score: 88 }, { label: "Devis", score: 81 }],
      analysis: {
        reasons: ["Demande de devis", "Intention d'achat B2B"],
        commitments: [],
        sla: { target: "4 h", remaining: "reste 3 h 05", pct: 77 },
        required: "Validation requise : un agent"
      },
      draft: {
        confidence: 88,
        text: "Bonjour M. Ouazzani, merci pour votre intérêt ! Le modèle Atlas est disponible en plusieurs finitions. Pour 30 unités avec livraison à Casablanca, je vous prépare un devis détaillé dès votre confirmation des options souhaitées.",
        alt: "Bonjour M. Ouazzani, excellente demande ! Nous pouvons bien équiper 30 unités Atlas à Casablanca. Confirmez-moi les options souhaitées et je vous adresserai le devis détaillé.",
        sources: ["Catalogue Atlas 2026", "Grille tarifaire B2B"]
      },
      attachments: [],
      outgoing: []
    },
    {
      id: "m6", sender: "Hassan Rami", contact: "h.rami@outlook.com", channel: "email",
      time: "07:30", order: null, status: "À valider",
      preview: "Bonjour, livrez-vous à Marrakech ? Et quels sont les frais et délais habituels ?",
      text: "Bonjour,\n\nLivrez-vous à Marrakech ? Et quels sont les frais et délais habituels ?\n\nMerci,\nH. Rami",
      category: "Question", risk: "Faible", riskScore: 18,
      tags: [{ label: "Question", score: 95 }, { label: "Livraison", score: 73 }],
      analysis: {
        reasons: ["Question logistique", "Réponse présente dans la FAQ"],
        commitments: [],
        sla: { target: "24 h", remaining: "reste 19 h", pct: 79 },
        required: "Validation optionnelle (politique Faible)"
      },
      draft: {
        confidence: 94,
        text: "Bonjour M. Rami, oui, nous livrons à Marrakech. Vous trouverez les modalités et frais de livraison sur notre page Livraison, ou je peux vous les confirmer sur demande. Bonne journée !",
        alt: "Bonjour M. Rami, tout à fait — la livraison à Marrakech est disponible. Les modalités détaillées sont sur notre page Livraison ; je reste à votre écoute.",
        sources: ["FAQ livraison §2"]
      },
      attachments: [],
      outgoing: []
    },
    {
      id: "m7", sender: "Imane Sbai", contact: "i.sbai@atlas-pro.ma", channel: "email",
      time: "07:12", order: null, status: "À valider",
      preview: "Bonjour, le modèle Atlas est-il disponible en bleu nuit ? Je souhaite commander 2 unités pour mon bureau.",
      text: "Bonjour,\n\nLe modèle Atlas est-il disponible en bleu nuit ? Je souhaite commander 2 unités pour mon bureau.\n\nBien à vous,\nI. Sbai",
      category: "Vente", risk: "Moyen", riskScore: 44,
      tags: [{ label: "Vente", score: 90 }, { label: "Question produit", score: 66 }],
      analysis: {
        reasons: ["Question produit", "Commande potentielle"],
        commitments: [],
        sla: { target: "4 h", remaining: "reste 2 h 48", pct: 70 },
        required: "Validation requise : un agent"
      },
      draft: {
        confidence: 89,
        text: "Bonjour Mme Sbai, le modèle Atlas est bien disponible en bleu nuit. Je vous prépare une offre pour 2 unités avec les finitions et options possibles — souhaitez-vous l'écran incluse ?",
        alt: "Bonjour Mme Sbai, bonne nouvelle : le bleu nuit est en stock. Je prépare votre offre pour 2 unités Atlas — dites-moi si vous souhaitez l'écran incluse.",
        sources: ["Stock Atlas — bleu nuit", "Catalogue Atlas 2026"]
      },
      attachments: [],
      outgoing: []
    }
  ],

  /* Message démo du direct animé (injecté puis retiré par le script) */
  demoMessage: {
    id: "demo1", sender: "Omar Fassi", contact: "+212 6 •• •• 71 03", channel: "whatsapp",
    time: "09:15", order: "CMD-84955", status: "À valider",
    preview: "Toujours rien reçu pour la commande prévue lundi. J'exige l'annulation ou un remboursement immédiat.",
    text: "Suite à ma commande CMD-84955 prévue lundi, je n'ai toujours rien reçu. J'exige l'annulation ou un remboursement immédiat.",
    category: "Réclamation", risk: "Élevé", riskScore: 72,
    tags: [{ label: "Réclamation", score: 89 }, { label: "Livraison", score: 74 }],
    analysis: {
      reasons: ["Livraison non reçue", "Exige annulation ou remboursement", "Commande en retard"],
      commitments: ["remboursement sous 5 jours"],
      sla: { target: "1 h", remaining: "reste 52 min", pct: 87 },
      required: "Validation requise : agent expérimenté"
    },
    draft: {
      confidence: 82,
      text: "Bonjour Omar, nous sommes désolés du retard de votre commande CMD-84955. Nous vérifions son statut auprès du transporteur et, à défaut de livraison effective, nous procédons au remboursement sous 5 jours ouvrés.",
      alt: "Bonjour Omar, nous comprenons votre frustration. La commande CMD-84955 est en cours de localisation ; sans livraison effective, un remboursement sous 5 jours ouvrés sera effectué.",
      sources: ["Politique de remboursement — v2.1", "Commande CMD-84955", "FAQ livraison §4"]
    },
    attachments: [],
    outgoing: []
  },

  /* ------------------------------------------------------------- catégories */
  categories: [
    { id: "reclamation", name: "Réclamation", count: 214, risk: "Élevé", attachments: ["PDF", "Image scannée"],
      desc: "Client mécontent : produit défectueux, livraison ratée, service décevant. Souvent accompagné de photos.",
      kw: ["réclamation", "remboursement", "cassé", "retard", "mécontent"], pos: [], neg: [],
      actions: { label: true, assign: false, extract: false, draft: true, notify: true, autosend: false } },
    { id: "facture", name: "Facture", count: 168, risk: "Moyen", attachments: ["PDF", "DOCX"],
      desc: "Demande ou question liée à une facture, un paiement, un reçu ou la TVA.",
      kw: ["facture", "paiement", "reçu", "tva", "duplicata"], pos: [], neg: [],
      actions: { label: true, assign: false, extract: true, draft: true, notify: false, autosend: false } },
    { id: "vente", name: "Vente", count: 97, risk: "Moyen", attachments: [],
      desc: "Demande de devis, de prix, de disponibilité produit ou d'options commerciales.",
      kw: ["devis", "prix", "disponible", "commande", "unités"], pos: [], neg: [],
      actions: { label: true, assign: false, extract: false, draft: true, notify: false, autosend: false } },
    { id: "question", name: "Question", count: 402, risk: "Faible", attachments: [],
      desc: "Question générale sans enjeu financier ni juridique, réponse présente dans la FAQ.",
      kw: ["horaires", "livraison", "information", "comment"], pos: [], neg: [],
      actions: { label: true, assign: false, extract: false, draft: true, notify: false, autosend: false } },
    {
      id: "stage", name: "Demande de stage", count: 0, risk: "Moyen", attachments: ["PDF", "DOCX", "Image scannée"],
      desc: "Étudiant ou candidat qui cherche un stage (PFE, stage d'été, alternance) et joint souvent un CV. Ne pas inclure les candidatures CDI.",
      kw: ["stage", "pfe", "cv", "alternance", "entreprise", "candidature"],
      pos: [
        "Bonjour, je suis étudiant en 3e année et je cherche un stage PFE chez vous à partir de janvier. CV joint.",
        "Candidature stage d'été — je souhaite rejoindre votre équipe marketing pendant 2 mois.",
        "Bonjour, stage alternance possible ? Je joins mon CV et ma lettre de motivation."
      ],
      neg: ["Candidature CDI — 5 ans d'expérience en comptabilité, je ne cherche pas de stage."],
      actions: { label: true, assign: true, extract: true, draft: true, notify: true, autosend: false }
    },
    { id: "newsletter", name: "Newsletter", count: 89, risk: "Faible", attachments: [],
      desc: "Inscription ou envoi régulier d'information marketing accepté — distinct du spam.",
      kw: ["newsletter", "inscription", "désabonnement", "actualités"], pos: [], neg: [],
      actions: { label: true, assign: false, extract: false, draft: false, notify: false, autosend: false } }
  ],

  /* ------------------------------------------------------ risque & politiques */
  riskPolicies: [
    { level: "Faible", validation: "Optionnelle (politique interne)", auto: "Possible — désactivé par défaut", delay: "24 h", alerts: "Résumé quotidien, aucune alerte" },
    { level: "Moyen", validation: "Un agent", auto: "Non", delay: "4 h", alerts: "Notification dans l'application" },
    { level: "Élevé", validation: "Agent expérimenté", auto: "Non", delay: "1 h", alerts: "Notification + e-mail du responsable" },
    { level: "Critique", validation: "Manager + 2e approbateur distinct", auto: "Jamais", delay: "15 min", alerts: "Alerte immédiate (app + Telegram)" }
  ],
  hardRules: [
    { id: "r1", cond: "Contient : avocat, tribunal, mise en demeure", to: "Critique", on: true },
    { id: "r2", cond: "Montant supérieur à 5 000 MAD", to: "Élevé", on: true },
    { id: "r3", cond: "Le brouillon promet un remboursement, un prix ou un délai", to: "Élevé", on: true },
    { id: "r4", cond: "Demande de suppression de données (RGPD)", to: "Élevé", on: true },
    { id: "r5", cond: "Contact identifié comme VIP", to: "au moins Moyen", on: false }
  ],
  riskStats: { distribution: [
      { level: "Faible", pct: 58 }, { level: "Moyen", pct: 27 },
      { level: "Élevé", pct: 12 }, { level: "Critique", pct: 3 }
    ],
    quality: [
      { k: "Risques manqués", v: "0,6 %" }, { k: "Sous-classifications", v: "1,1 %" },
      { k: "Alertes justes", v: "98 %" }, { k: "Règles actives", v: "12" }
    ]
  },

  /* --------------------------------------------------------- suspects & spam */
  spam: {
    counters: { blocked: 41, suspects: 3, fp: "0,4 %", quarantine: 2, rail: 44 },
    lists: {
      suspects: [
        { id: "s1", from: "promo-auto.ma", channel: "email", score: 62, reason: "Promotion non sollicitée, liens raccourcis" },
        { id: "s2", from: "recrutement-rapide.co", channel: "email", score: 71, reason: "Demande de transfert bancaire, ton urgent" },
        { id: "s3", from: "+212 661 •• •• 09", channel: "whatsapp", score: 58, reason: "Message en chaîne, répétition élevée" }
      ],
      spam: [
        { id: "sp1", from: "prix-gagnant-maroc.xyz", channel: "telegram", score: 96, reason: "Loto non sollicité, lien de paiement" },
        { id: "sp2", from: "crypto-invest-247", channel: "facebook", score: 92, reason: "Escroquerie financière" },
        { id: "sp3", from: "offres-emploi-urgent.net", channel: "email", score: 89, reason: "Arnaque à l'emploi, demande de frais" },
        { id: "sp4", from: "+212 700 •• •• 12", channel: "whatsapp", score: 87, reason: "Message en chaîne + lien raccourci" },
        { id: "sp5", from: "contact@promo-intl.top", channel: "email", score: 85, reason: "Bombing promotionnel, expéditeur récent" }
      ],
      quarantine: [
        { id: "q1", from: "paiement-secure.co", channel: "email", score: 99, reason: "Domaine imitant une banque — phishing", note: "Liens neutralisés, pièces jointes retirées" },
        { id: "q2", from: "facture_2026.zip", channel: "whatsapp", score: 98, reason: "Archive contenant un exécutant (EICAR)", note: "Fichiers bloqués par ClamAV" }
      ],
      newsletters: [
        { id: "n1", from: "newsletter@atlas-tech.ma", channel: "email", score: 12, reason: "Inscription confirmée, lien de désinscription présent" },
        { id: "n2", from: "offres@orange.ma", channel: "email", score: 8, reason: "Newsletter commerciale acceptée" },
        { id: "n3", from: "news@startup-dari.com", channel: "email", score: 15, reason: "Envoi mensuel, aucun signal d'arnaque" }
      ]
    },
    blocklist: ["arnaques-intl.top", "faux-service-client.com"],
    settings: { links: true, neutralize: true, quarantineExec: true }
  },

  /* ------------------------------------------------------------- candidats */
  candidates: [
    { id: "c1", name: "Yasmine Berrada", school: "ENCG Casablanca", skills: ["Python", "SQL", "Excel"], type: "PFE", duration: "6 mois", availability: "Janvier 2027", channel: "email", status: "En cours",
      formation: "Master en gestion — parcours data", languages: ["Français", "Anglais", "Arabe"], contact: "y.berrada@encg.ac.ma",
      files: [{ n: "CV_Yasmine_Berrada.pdf", m: "245 Ko · Scan antivirus OK" }, { n: "Lettre_motivation.pdf", m: "120 Ko · Scan antivirus OK" }] },
    { id: "c2", name: "Mehdi Zahraoui", school: "Faculté des Sciences, Rabat", skills: ["Java", "Angular", "Git"], type: "Stage d'été", duration: "2 mois", availability: "Juin 2027", channel: "whatsapp", status: "Nouveau",
      formation: "Licence informatique — 4e année", languages: ["Français", "Anglais"], contact: "+212 6 •• •• 22 14",
      files: [{ n: "CV_Mehdi_Zahraoui.pdf", m: "198 Ko · Scan antivirus OK" }] },
    { id: "c3", name: "Salma El Fassi", school: "ISCAE", skills: ["Excel", "Comptabilité", "Sage"], type: "PFE", duration: "4 mois", availability: "Mars 2027", channel: "email", status: "Nouveau",
      formation: "Master comptabilité et contrôle de gestion", languages: ["Français", "Arabe", "Espagnol"], contact: "s.elfassi@iscae.ac.ma",
      files: [{ n: "CV_Salma_El_Fassi.docx", m: "86 Ko · Scan antivirus OK" }] },
    { id: "c4", name: "Amine Bennis", school: "ENSIAS", skills: ["Python", "Machine Learning", "PyTorch"], type: "Alternance", duration: "12 mois", availability: "Immédiate", channel: "telegram", status: "Entretien",
      formation: "Cycle ingénieur — génie logiciel", languages: ["Français", "Anglais"], contact: "@amine_bennis",
      files: [{ n: "CV_Amine_Bennis.pdf", m: "210 Ko · Scan antivirus OK" }, { n: "Portfolio.zip", m: "2,1 Mo · Scan antivirus OK" }] },
    { id: "c5", name: "Lina Haddad", school: "Université Bordeaux", skills: ["Figma", "UX", "Recherche utilisateur"], type: "Stage d'été", duration: "3 mois", availability: "Juillet 2027", channel: "facebook", status: "Nouveau",
      formation: "Master design d'interaction", languages: ["Français", "Anglais"], contact: "lina.haddad@u-bordeaux.fr",
      files: [{ n: "CV_Lina_Haddad.pdf", m: "174 Ko · Scan antivirus OK" }] }
  ],
  candidateStatuses: ["Nouveau", "En cours", "Entretien", "Refusé", "Offre", "Archivé"],

  /* ----------------------------------------------------------- statistiques */
  stats: {
    kpis: [
      { label: "Première réponse", to: 14, unit: "min", note: "médiane sur 7 jours" },
      { label: "Brouillons acceptés", to: 62, unit: "%", note: "sans modification : 41 %" },
      { label: "Messages traités", to: 1284, unit: "", note: "14 derniers jours" },
      { label: "Délais respectés", to: 96, unit: "%", note: "SLA par niveau de risque" }
    ],
    channels: [
      { name: "Email", color: "#475569", value: 486 },
      { name: "WhatsApp", color: "#15803D", value: 372 },
      { name: "Telegram", color: "#0369A1", value: 261 },
      { name: "Facebook", color: "#1D4ED8", value: 165 }
    ],
    days: [
      { d: "26/11", v: 82 }, { d: "27/11", v: 96 }, { d: "28/11", v: 74 }, { d: "29/11", v: 110 },
      { d: "30/11", v: 121 }, { d: "01/12", v: 64 }, { d: "02/12", v: 58 }, { d: "03/12", v: 97 },
      { d: "04/12", v: 103 }, { d: "05/12", v: 88 }, { d: "06/12", v: 115 }, { d: "07/12", v: 92 },
      { d: "08/12", v: 70 }, { d: "09/12", v: 114 }
    ],
    riskDist: [
      { level: "Faible", pct: 58 }, { level: "Moyen", pct: 27 },
      { level: "Élevé", pct: 12 }, { level: "Critique", pct: 3 }
    ],
    quality: [
      { cat: "Réclamation", p: 94, r: 91, f: 92 },
      { cat: "Facture", p: 97, r: 95, f: 96 },
      { cat: "Vente", p: 89, r: 84, f: 86 },
      { cat: "Question", p: 96, r: 98, f: 97 },
      { cat: "Demande de stage", p: 90, r: 85, f: 87 },
      { cat: "Macro (moyenne)", p: 93, r: 91, f: 92, bold: true }
    ],
    delays: [
      { level: "Faible", median: "42 min", target: "24 h", met: 99 },
      { level: "Moyen", median: "1 h 12", target: "4 h", met: 97 },
      { level: "Élevé", median: "34 min", target: "1 h", met: 91 },
      { level: "Critique", median: "11 min", target: "15 min", met: 94 }
    ],
    suggestion: { count: 38, topic: "partenariat" }
  },

  /* ------------------------------------------------------------ canaux/équipe */
  channels: [
    { id: "gmail", name: "Email — Gmail", logo: "G", color: "#475569", status: "Connecté", tone: "ok",
      detail: "commerci@atlas-maroc.ma · dernière synchronisation il y a 2 min",
      metas: [{ k: "Messages / 7 j", v: "486" }, { k: "Jeton OAuth", v: "actif — 11 j" }] },
    { id: "wa", name: "WhatsApp Business", logo: "W", color: "#15803D", status: "Connecté", tone: "ok",
      detail: "+212 661 •• •• 01 · fenêtre de service 24 h",
      metas: [{ k: "Messages / 7 j", v: "372" }, { k: "Allowance mensuelle", v: "312 / 1 000" }] },
    { id: "tg", name: "Telegram Bot", logo: "T", color: "#0369A1", status: "Connecté", tone: "ok",
      detail: "@atlas_support_bot · webhook vérifié par secret",
      metas: [{ k: "Messages / 7 j", v: "261" }, { k: "Latence moyenne", v: "0,8 s" }] },
    { id: "fb", name: "Facebook Messenger", logo: "f", color: "#1D4ED8", status: "Action requise", tone: "warn",
      detail: "Page Atlas Maroc · Meta app review en attente — Messenger inactif",
      metas: [{ k: "Messages / 7 j", v: "0" }, { k: "Statut Meta", v: "en attente" }] }
  ],
  validationRules: [
    { id: "v1", label: "Faible — envoi automatique autorisé", note: "Recommandé : désactivé. L'humain reste dans la boucle.", checked: false, forced: false },
    { id: "v2", label: "Moyen — validation par un agent obligatoire", note: "Un membre de l'équipe suffit.", checked: true, forced: false },
    { id: "v3", label: "Élevé — agent expérimenté requis", note: "Agent senior ou manager.", checked: true, forced: false },
    { id: "v4", label: "Critique — double validation (manager + 2e approbateur distinct)", note: "Verrou serveur : ne peut pas être désactivé.", checked: true, forced: true }
  ],
  team: [
    { name: "Amine Khaldi", email: "amine@atlas.ma", role: "Admin", can: "Tout — y compris Critique" },
    { name: "Fatima Naciri", email: "fatima@atlas.ma", role: "Agent senior", can: "Jusqu'à Élevé" },
    { name: "Jonas Pereira", email: "jonas@atlas.ma", role: "Agent", can: "Jusqu'à Moyen" },
    { name: "Leïla Berrada", email: "leila@atlas.ma", role: "Agent", can: "Jusqu'à Faible" }
  ],

  /* --------------------------------------------------------- jobs reclassement */
  reclass: {
    jobId: "job-2026-1209-01", category: "Demande de stage", total: 1840,
    tabs: {
      sure: [
        { id: "u1", from: "Sanae Alaoui", excerpt: "Bonjour, je cherche un stage PFE en finance à partir de février…", old: "Non classé", score: 0.93 },
        { id: "u2", from: "Othmane Riffi", excerpt: "Candidature stage d'été — master marketing, CV joint.", old: "Vente", score: 0.91 },
        { id: "u3", from: "Meryem Bakkali", excerpt: "Stage alternance développement web possible ? CV ci-joint.", old: "Question", score: 0.90 }
      ],
      check: [
        { id: "v1", from: "Karim Doukkali", excerpt: "Je souhaite rejoindre votre équipe cet été, voici mon parcours.", old: "Non classé", score: 0.64, verdict: null },
        { id: "v2", from: "Nawal Serrhini", excerpt: "Vous accueillez des stagiaires ? Je suis en L3 informatique.", old: "Question", score: 0.61, verdict: null },
        { id: "v3", from: "Anas Belkacem", excerpt: "Suite à notre échange, je vous fais suivre mon CV pour le poste.", old: "Vente", score: 0.57, verdict: null }
      ],
      rejected: [
        { id: "x1", from: "Groupe Atlas", excerpt: "Facture n° FA-2026-1142 pour le mois de novembre.", old: "Facture", score: 0.12, why: "Aucun signal de stage" },
        { id: "x2", from: "Rachid Tazi", excerpt: "Mise en demeure — réf. LA-2026-118.", old: "Réclamation", score: 0.08, why: "Aucun signal de stage" },
        { id: "x3", from: "Claire Dubois", excerpt: "Vos horaires samedi, c'est bien de 9 h à 18 h ?", old: "Question", score: 0.05, why: "Aucun signal de stage" }
      ]
    },
    counts: { sure: 41, check: 22, rejected: 1185 }
  },

  /* ------------------------------------------------------------ auth (démo) */
  demoCreds: { email: "demo@atlas.ma", password: "inbox2026" },
  async login(email: string, password: string): Promise<{ ok: boolean; error?: string }> {
    await this._wait(950);
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) return { ok: false, error: "Adresse e-mail invalide." };
    if (password.length < 6) return { ok: false, error: "Le mot de passe doit contenir au moins 6 caractères." };
    return { ok: true };
  },
  async logout(): Promise<{ ok: boolean }> {
    await this._wait(250);
    return { ok: true };
  },

  /* ------------------------------------------------------------ actions API */
  _wait(ms: number): Promise<void> { return new Promise(r => setTimeout(r, ms)); },
  async approveDraft(id: string) { await this._wait(1100); return { ok: true, id, sentAt: new Date().toISOString() }; },
  async requestSecondApproval(id: string) { await this._wait(800); return { ok: true, id, approvers: ["fatima@atlas.ma", "amine@atlas.ma"] }; },
  async testWebhook(channel: string) { await this._wait(700); return { ok: true, channel, latencyMs: 180 + Math.round(Math.random() * 220) }; },
  async testCategory(id: string, sample: number) { await this._wait(900); return { ok: true, id, correct: 18, total: sample }; },
  async regenerateDraft(id: string) { await this._wait(900); return { ok: true, id }; },
  async runReclassification(onProgress: (p: number, n: number) => void): Promise<{ ok: boolean; total: number }> {
    const total = this.reclass.total, dur = 8000, t0 = performance.now();
    return new Promise<{ ok: boolean; total: number }>(resolve => {
      const step = (now: number) => {
        const p = Math.min(1, (now - t0) / dur);
        const eased = 1 - Math.pow(1 - p, 3);
        onProgress(p, Math.round(total * eased));
        if (p < 1) requestAnimationFrame(step); else resolve({ ok: true, total });
      };
      requestAnimationFrame(step);
    });
  },
  async exportCandidates(rows: Candidate[]) {
    const head = ["Nom", "École", "Compétences", "Type", "Durée", "Disponibilité", "Canal", "Statut"];
    const esc = (v: unknown): string => '"' + String(v).replace(/"/g, '""') + '"';
    const csv = "\uFEFF" + [head.map(esc).join(";")]
      .concat(rows.map(c => [c.name, c.school, c.skills.join(" | "), c.type, c.duration, c.availability, c.channel, c.status].map(esc).join(";")))
      .join("\r\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "candidats_social_inbox.csv";
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
    return { ok: true, rows: rows.length };
  }
}
/* Le store réactif lit et mute ces données ; les méthodes simulent la latence réseau. */
