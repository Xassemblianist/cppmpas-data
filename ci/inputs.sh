#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# ci/inputs.sh build DEST | ci/inputs.sh cases DEST ID...
# Downloads the pinned tarballs of the given role(s) from this repository's `inputs` release into DEST
# and checks each against ci/upstream.sha256. ci/upstream.tsv records where each tarball came from;
# the workflows do not fetch from those URLs, because GitHub's generated archives are not promised to be byte-stable, but for
# MPAS-Limited-Area: it has no licence that lets this repository hand it on. If its archive ever comes with other bytes, the check
# below stops every case with a cut region; then compare the files with commit 657d897 and pin the new SHA-256.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
mode=${1:?use build, cases or region}
dest=${2:?download directory required}
shift 2
case "$mode" in
    build) roles=(build) ;;
    cases)   # RG24, RGR, RGR24, RGCP, RGCP24, RGCPR, RGOV, RGOFF, RGKF, RGNMP, RGCFT, RGSFC, RGTDK, RGTHA, RGRE, RGCPRE, RGCPRRE, RGCPTHA, RGCPKF, RGCPTDK, RGCPNTK, RGCPNMP, RGCPCFT, RGCPCAM, RGCPYSU, RGCPYSO, RGMYNN, RGCPOV, RGCPOFF, RGLY, RGSND, RGCPSND, RGKFSND, RGOML, RGCAM and the single-option cases RGOVLN ... RGGRN and the Noah-MP option cases RGNMA ... RGNMH and the scheme-off cases RGXLW ... RGCPXSFC and RGMY2 and RGXT use RG's inputs; the larger-mesh cases also RG's first-guess file; RGDEF, RGDT, RGCP120, RGURB and RGKF120 are RG120's; RGKFV48 is RGV48's; RGL, RGLR, RGCPL and RGCPLR add the regional static archive, the region tool and the 6-hourly first guess; RGSST, RGCPSST, RGSSTYE and the surface-update parts with config_sst_update (RGSUS, RGSUSD, RGSUST and their RGCPSU twins) add RGSST's 6-hourly surface files, the other parts (RGSUD, RGSUT, RGSUDT, RGCPSUD, RGCPSUT, RGCPSUDT) use RG's inputs; RGOFF's switches one at a time (RGOSCU ... RGOSYSU, RGCPOSCU ... RGCPOSSNO) use RG's inputs; the year-end cases RGYE, RGCPYE, RGCPNMPYE, RGCAMYE and RGOVLELYE use RG's inputs; RGIAU adds RGL's inputs for its 06 UTC analysis; the dynamics-coefficient cases RGDYA, RGDYB, RGDYC, RGDYD, RGCPDYA and RGCPDYAP4 use RG's inputs, RGDYL and RGDYM RGL's; the diagnostic-field cases RGDG, RGPV, RGCPDG and RGDGP4 use RG's inputs; RGUGWP and RGNGW add NCAR's topo_ugwp data set and ugwp_limb_tau.nc; RGTHAG, RGCPTHAG and RGTHAGP4 add NCAR's GOCART aerosol climatology QNWFA_QNIFA_SIGMA_MONTHLY.dat; the multi-rank cases MWP2 ... RGCPSNDP4 use their one-rank case's; SCLES and SCTKE use SC's
        resolved=$(python3 "$root/ci/cases.py" inputs "$@")
        read -ra ids <<< "$resolved"
        set -- "${ids[@]}"
        roles=()
        static=false
        for id in "$@"; do
            case "$id" in  # an option set on 48 ranks (SET_CASES) reads its one-rank case's inputs
                RGNP48|RGCPNP48|RGNL41P48|RGCPNL41P48|SCP48) ;;
                RGV48P48) id=RGV48B ;;  # with the published static file
                *P48) id=${id%P48} ;;
            esac
            case "$id" in
                RG24|RGR|RGR24|RGCP|RGCP24|RGCPR|RGLY|RGSND|RGCPSND|RGKFSND|RGOML|RGCAM|RGOVLN|RGOVLR|RGOVLM|RGOVLE|RGOVLX|RGOVLEL|RGOVLXL|RGMPT|RGNMIC|RGGRN|RGOV|RGOFF|RGKF|RGNMP|RGCFT|RGSFC|RGTDK|RGTHA|RGRE|RGCPRE|RGCPRRE|RGCPTHA|RGCPKF|RGCPTDK|RGCPNTK|RGCPNMP|RGCPCFT|RGCPCAM|RGCPYSU|RGCPYSO|RGMYNN|RGCPOV|RGCPOFF|RGMYL|RGMYP|RGMYM|RGMYB|RGMYC|RGMYD|RGMYT|RGXLW|RGXSW|RGXPBL|RGXMP|RGXLSM|RGCPXLW|RGCPXSW|RGCPXPBL|RGCPXMP|RGCPXLSM|RGCPXSFC|RGMY2|RGNMA|RGNMB|RGNMC|RGNMD|RGNME|RGNMF|RGNMG|RGNMH|RGXT|RGYE|RGCPYE|RGCPNMPYE|RGCAMYE|RGOVLELYE|RGCDLW|RGCDSW|RGCDRAD|RGCDCU|RGCDPBL|RGCDBK|RGCDBS|RGCPCDLW|RGCPCDSW|RGCPCDRAD|RGCPCDCU|RGCPCDPBL|RGCPCDBK|RGCPCDBS|RGSUD|RGSUT|RGSUDT|RGCPSUD|RGCPSUT|RGCPSUDT|RGOSCU|RGOSGW|RGOSCLD|RGOSALB|RGOSSNO|RGOSYSU|RGCPOSCU|RGCPOSGW|RGCPOSCLD|RGCPOSALB|RGCPOSSNO|RGDYA|RGDYB|RGDYC|RGDYD|RGCPDYA|RGCPDYAP4|RGDG|RGPV|RGCPDG|RGDGP4|RGSTR|RGSTRP4|RGNMO[A-H]|RGPO[CTR]|RGPO[CRKDFXHPQY]P4|RGRREC|RGRSGL|RGFLT|RGDIR|RGREC30|RGTSN|RGAPX|RGRATT|RGPIOP4|RGPIOSP4|RGPIODP4|RGFLT1|RGAPH|RGOVW|RGABS|RGMON|RGWA|RGCPWA) ids=(RG) ;;
                RGNL26|RGNL41|RGNL54|RGNL55|RGNL80|RGNL100|RGCPNL26|RGCPNL41|RGCPNL54|RGCPNL55|RGCPNL80|RGCPNL100|RGNL41P48|RGCPNL41P48|RGNL41T30|RGCPNL41T30|RGNL80T30|RGCPNL80T30|RGNL41T30P4|RGCPNL41T30P4|RGNL80T30P4|RGCPNL80T30P4) ids=(RG) ;;
                RGIVBF|RGCPIVAF|RGDYAF|RGCPDYAF|RGNL41F|RGCPNL41F|RGNL54F|RGCPNL54F) ids=(RG) ;;
                RG60|RG60L|RG60H|RG60LP2|RGCP60|RGCP60H|RGCP60P2|RG60DT20|RG60L6|RG60LP4|RGPOM60) ids=(RG RG60) ;;
                RGL60|RGCPL60|RGTUL60) ids=(RG RGL RG60) ;;
                RG30|RG30P4) ids=(RG RG30) ;;
                RGL30) ids=(RG RGL RG30) ;;
                RG480|RGCP480|RG480D25|RGCP480D25|RG642D10|RGCP642D10|RG162S15|RGCP162S15|RG92S15|RGCP92S15|RG480S15P4|RGCP480S15P4|RGRE12C|RG480S15|RG480S1200|RGCP480S15|RGCP480S1200|RG642|RG252|RG252S15|RG162|RG92|RG42|RG42S15|RG12|RG12S15|RG12S300|RGCP642|RGCP252|RGCP252S15|RGCP162|RGCP92|RGCP42|RGCP42S15|RGCP12|RGCP12S15|RGCP12S300|RG12L240|RG642L240|RGCP642L240|RGRE12L240|RGCP480P4|RG480S600|RGCP480S600|RGCP480S130) ids=(RG RG480) ;;
                RGVRH|RGCPVRH) ids=(RG RGVR GEOG) ;;
                RGDT20|RGDT20P4|RGCPDT20P4|RGR5P14|RGR5P12|RGR5P21|RGR5P41|RGR5P42|RGR5P24|RGCPR5P42|RGCPR5P14|RGCPR5P41|RGBLKP4|RGCPBLKP4|RGBLKP2|RGMETP4|RGCPMETP4|RGRAUX|RGRAUXF|RGCPRAUXF|RGSTRSTAMP|RGRQUOTE|RGRCR|RGSNDCR|RGDATE|RGDATE2|RGLW14|RG384|RG40|RG40S3|RGCP160D11|RGN10243|RGNOSST|RGCPNOSST|RGCDF1|RGCDF2|RGSOIL5|RGSOIL6|RGSOIL7|RGSOIL8|RGCPSOIL8|RGNMPRUC|RGNMPRUCD10|RGNMTEXTRA|RGNMTORDER|RGNMTUNUSED|RGOVSW|RGCPOVSW|RGPOHR|RGPOK|RGPOCU|RGCPPOK|RGCPPOCU|RGDT20P2|RGLEN16|RGCPLEN20|RGAPR|RGCPSEP|RGCAM1869|RGSND2|RGCPSND2|RG72|RGCP72|RGTHAD10P4|DT130P4|RGPOM720P2|RGPOMTP4|RGPOPTP4|RGPOMP2|RGPOPP2|RGPOMP4|RGPOM|RGPOP) ids=(RG) ;;
                RGZERO|RGEQUAL|RGEQUALR|RGWARN|RGOVER|RGDOVER|RGHIST|RGNODIAG|RGAUX|RGAUXREV|RGAUXOFF|RGAUXDIA|RGAUXSAME|RGAUXNONE|RGAUXONCE|RGMAX|RGCPAUX|RGCPAUXREV|RGCPAUXOFF|RGCPAUXDIA|RGCPAUXSAME|RGCPAUXNONE|RGCPAUXONCE|RGCPMAX|RGCPTHAAUX|RGCPTHAAUXREV|RGCPTHAAUXOFF|RGCPTHAAUXDIA|RGCPTHAAUXSAME|RGCPTHAAUXNONE|RGCPTHAAUXONCE|RGCPTHAMAX|RGSCA|RGVEL|RGNL101|RGCPNL101|RGINTOK|RGTH|RGSTRAEX|RGR24MULT|RGR24TS|RGNM|RGCPNM|RGLOG|RGMPTH|RGNL127|RGCPNL127|RGDAC|RGCPDAC|RGSTP|RGDUR|RGRAY|RGRAY2|RGCAMD|RGCAMD8|RGPDF|RGLESV|RGINVAR|RGBOOT|RGINACTD|RGINACTR|RGRECDIA) ids=(RG) ;;
                RGPIO1S0P2|RGPIO1S1P2|RGPIO1S2P2|RGPIO2S0P2|RGPIO2S1P2|RGPIO0S2P2|RGPIO1S0P4|RGPIO1S1P4|RGPIO1S4P4|RGPIO2S0P4|RGPIO2S2P4|RGPIO4S0P4|RGPIO4S1P4|RGPIO0S3P4|RGPIO1S0P8|RGPIO1S1P8|RGPIO1S8P8|RGPIO2S0P8|RGPIO2S1P8|RGPIO2S4P8|RGPIO4S0P8|RGPIO4S1P8|RGPIO4S2P8|RGPIO8S0P8|RGPIO8S1P8|RGPIO0S2P8|RGPIO0S4P8|RGPIO1S0P16|RGPIO1S1P16|RGPIO1S16P16|RGPIO2S0P16|RGPIO2S1P16|RGPIO2S8P16|RGPIO4S0P16|RGPIO4S1P16|RGPIO4S4P16|RGPIO8S0P16|RGPIO8S1P16|RGPIO8S2P16|RGPIO16S0P16|RGPIO16S1P16|RGPIO0S4P16|RGCPPIO1S0P4|RGCPPIO1S1P4|RGCPPIO1S4P4|RGCPPIO2S0P4|RGCPPIO2S1P4|RGCPPIO2S2P4|RGCPPIO4S0P4|RGCPPIO4S1P4|RGCPPIO0S2P4|RGCPPIO2S3P8) ids=(RG) ;;
                RGLPIO2S2P4|RGLUS|RGLRK3|RGLZERO|RGLHIST|RGIAUH|RGLBC3|RGLBC1) ids=(RG RGL) ;;
                RGUGWPP4) ids=(RG UGWP) ;;
                RGD12|RGCPD12|RGCPD15|RGKFD15|RGCPTHAD30|RGCPTHAD12|RGD12P4|RGCPD12P4|RGNP6|RGNP12|RGNP32|RGCPNP6|RGCPNP12|RGCPNP32|RGIVP12|RGCPIVP12|RGS15|RGDT3|RGDT25|RGCPS15|RGCPDT6|RGCPDT25|RGKFDT3|RGTHADT6|RGTHADT10|RGCPTHAS90|RGCPTHADT2|RGCPTHAS135|RGCPTHADT5|RGCPTHAD315|RGCPTHAD585|RGCPTHADT15) ids=(RG) ;;
                RGSSTR30P14|RGSSTR30P41|RGCPSSTR30P14|RGCPSSTR30P41) ids=(RG RGSST) ;;
                RGTHAGR6P14|RGTHAGR6P41) ids=(RG GOCART) ;;
                RGIAUR5P14|RGIAUR5P41) ids=(RG RGL) ;;
                RGKFR6P14|RGKFR6P41|RGNMPR6P14|RGNMPR6P41|RGCFTR6P14|RGCFTR6P41|RGSFCR6P14|RGSFCR6P41|RGTDKR6P14|RGTDKR6P41|RGTHAR6P14|RGTHAR6P41|RGCAMR5P14|RGCAMR5P41|RGOMLR5P14|RGOMLR5P41|RGRER6P14|RGRER6P41|RGOVR6P14|RGOVR6P41|RGOFFR6P14|RGOFFR6P41|RGCPRER5P14|RGCPRER5P41|RGCPOVR6P14|RGCPOVR6P41|RGCPOFFR6P14|RGCPOFFR6P41) ids=(RG) ;;
                RGD15|RGCPD15R|RGD30|RGCPD30) ids=(RG) ;;
                RG480D12|RG480D15|RG480D40|RGCP480D12|RGCP480D15|RGCP480D40) ids=(RG RG480) ;;
                RGV48RS120|RGV48RS180|RGCPV48S120|RGCPV48S180) ids=(RG RGV48 GEOG) ;;
                RGLS600|RGLS360|RGCPLS600|RGCPLS360) ids=(RG RGL) ;;
                RGCP120D10|RG120D6|RG120D15|RGCP120D6|RGCP120D15|RG120D10|RG120DT20|RGCP120DT20) ids=(RG RG120) ;;
                SCLESH|SCTKEH|SCNM|SCMIX|SCRK3|SCMPT|SCBUK|SCTKESP) ids=(SC) ;;
                MWRK3|MWDIAG|MWSTR|MWPER) ids=(MW) ;;
                RGTHAS15|RGTHADT20|RGCPKFDT4|RGCPKFDT20) ids=(RG) ;;
                RGTHA120|RGCPTHA120|RGPOPM120|RGTHA120P4) ids=(RG RG120) ;;
                RGLTKF15) ids=(RG RGL RGCPF GEOG) ;;
                JWDT5|JWDTP4|JWDIAG) ids=(JW) ;;
                DT121|DT121A|DT130|DT130A|DT134|DT134A|DT3|CPDT3|RGZT28|RGZT34|RGCPZT28|RGCPZT34) ids=(RG) ;;
                RGTHAW|RGTHAI|RGPOG|RGPOGP4|RGCPTHAW|RGCPTHAI|RGPOHG|RGTHAIP4|RGTHAWP4) ids=(RG GOCART) ;;
                SCSED63T) ids=(SC) ;;
                SCDT1|SCDT2|SCDT6|SCDT6P4|SCLESDT6|SCTKEDT6|SCY6|SCSED90|SCSED129|SCLESSED|SCTKESED|SCSEDP4) ids=(SC) ;;
                SCDZ20|SCLESDZ250|SCTKEDZ250|SCY2DZ250|SCY2DZ250P4|SCDZ|SCDZP4|SCSEDU|SCDZ450|SCDZ450P4|SCM2DZ450|SCSEDDZ450) ids=(SC build) ;;  # MPAS's source for the patched init (ci/sclev)
                MWDT1|MWDT2|MWDT7|MWDT3P4|MWNL4|MWNL25|MWNL256) ids=(MW) ;;
                JWDT3|JWDT750|JWDTP2|JWDTP8) ids=(JW) ;;
                JW642L4|JW642L256) ids=(JW RG480) ;;
                JW30|JW30S180) ids=(JW RG30) ;;
                MWDT3) ids=(MW) ;;
                RGVR|RGVRL) ids=(RG RGVR GEOG) ;;
                RG120|RG120L|RGKF120|RGNL41M120|RGCPNL41M120|RGDEF|RGDT|RGCP120|RGURB|RGNMOU) ids=(RG RG120) ;;
                RGV48|RGV48L|RGKFV48|RGV48R|RGCPV48|RGV48RP2|RGV48RP3|RGV48RP6|RGCPV48P3|RGCPV48P6|RGV48RP4|RGCPV48P2|RGCPV48P4|RGV48RP8|RGCPV48P8) ids=(RG RGV48 GEOG) ;;
                RGKFR48) ids=(RG RGV48 RGCPF GEOG) ;;
                RGL|RGLR|RGCPL|RGCPLR|RGIAU|RGLONE|RGLREF|RGRECLBC|RGIAUN|RGIAUA|RGDYL|RGDYM|RGDYO) ids=(RG RGL) ;;
                RGCPF10|RGCPIVF|RGCPF08|RGCPF06|RGCPF06L80|RGCPF05|RGCPF03|RGCPT06|RGCPT03|RGLT15|RGLT05) ids=(RG RGL RGCPF GEOG) ;;
                RGCPLP4|RGCPLP8|RGCPLRP4|RGCPLRP8) ids=(RG RGL) ;;
                RGLSND|RGCPLSND|RGLSNDP4|RGCPLSNDP4|RGLED|RGCPLED) ids=(RG RGL) ;;
                RGLT075|RGLT0375|RGLT0375N|RGCPF075|RGCPF0375|RGCPF0375N|RGCPF15|RGCPF30) ids=(RG RGL RGCPF GEOG) ;;
                RGCPF10P4|RGCPF06P3|RGCPF06P4|RGCPF06P16|RGCPF06P10|RGCPF03P4|RGCPF03P6|RGCPF03P8) ids=(RG RGL RGCPF GEOG) ;;
                RGCPVL|RGLTVL|RGCPVLP4|RGCPVLP6|RGCPVLP8|RGLTVLP4|RGLTVLP3) ids=(RG RGL RGV48 GEOG) ;;
                RGCPT06P4|RGCPT03P4|RGLT15P3|RGLT15P4|RGLT15P16|RGLT15M4|RGLT15B4|RGLT15P10) ids=(RG RGL RGCPF GEOG) ;;
                RGLS|RGCPLS|RGLSS15|RGCPLSS15|RGLSP4|RGCPLSP4|RGLSS15P4|RGCPLSS15P4) ids=(RG RGL) ;;
                RGVS|RGCPVS|RGVSS15|RGCPVSS15|RGVSP4|RGCPVSP4|RGVSS15P4|RGCPVSS15P4) ids=(RG) ;;
                RGV48S15|RGCPV48S15|RGV48S720|RGCPV48S720|RGV48S150) ids=(RG RGV48); static=true ;;
                RG120R|RGCP120R|RG120RP2|RGCP120RP2|RG120RP4|RGCP120RP4) ids=(RG RG120) ;;
                RGL60P2|RGCPL60P2) ids=(RG RGL RG60) ;;
                RGYC|RGCPYC|RGCPLY|RGCPSTR|RGFEB|RGCPFEB|RGJUL|RGCPJUL) ids=(RG) ;;
                RG60S300|RGCP60S300) ids=(RG RG60) ;;
                RGL60S300|RGCPL60S300) ids=(RG RGL RG60) ;;
                RGCPF03S15|RGCPF03S12|RGLT15S60|RGCPF15S60|RGCPF30S150|RGCPF03S15P4) ids=(RG RGL RGCPF GEOG) ;;
                RGD5|RGCPD5) ids=(RG) ;;
                RG120D10P4|RGCP120D10P4) ids=(RG RG120) ;;
                RG60R) ids=(RG RG60) ;;
                RG60STM) ids=(RG RG60 STM) ;;
                RG60WIN) ids=(RG RG60 WIN) ;;
                RGL60STM) ids=(RG RGL RG60 STM STML) ;;
                RGL60WINR) ids=(RG RGL RG60 WIN WINL) ;;
                RGL90) ids=(RG RGL) ;;
                RGCPL30|RGCPL30S3) ids=(RG RGL RG30) ;;
                RGVRHR|RGCPVRHR) ids=(RG RGVR GEOG) ;;
                RGLF30|RGLF30I|RGLF30IP4|RGCPLF30|RGCPLF30I) ids=(RG RGL RG30) ;;
                RGLF15|RGLF15I|RGCPLF15|RGCPLF15I) ids=(RG RGL RG15) ;;
                RGLSTR|RGCPLSTR|RGCPLP2|RGCPLRP2) ids=(RG RGL) ;;
                RGPOM480|RGPOP480) ids=(RG RG480) ;;
                RGYEV48|RGCPYEV48|RGPOMV48|RGPOPV48|RGV48B) ids=(RG RGV48); static=true ;;
                RGIAUS15|RGIAUDT20) ids=(RG RGL) ;;
                RGCPTHAGS15|RGCPTHAGDT20|RGTHAGP2) ids=(RG GOCART) ;;
                JW642|JW642L41|JW642DT) ids=(JW RG480) ;;
                MWNL41|MWY2|MWD2) ids=(MW) ;;
                SCY2|SCD2) ids=(SC) ;;
                RGCPF0276|RGLT0375P4) ids=(RG RGL RGCPF GEOG) ;;
                RGLTC|RGLUSC|RGCPTC|RGLTCS15|RGCPTCS15|RGLTW|RGCPTW) ids=(RG RGL RGV48 GEOG) ;;
                RGINREC|RGSSTPKG|RGRECSFC|RGSFCZERO|RGSUSDATE|RGSUSREF|RGSUSROT|RGSSTROT|RGSSTREF|RGSSTTOK|RGSST|RGCPSST|RGSSTD11|RGTUT|RGTUTP2|RGTUTP4|RGTUTR|RGSSTD|RGSSTI|RGSSTT|RGSSTF|RGSSTH|RGSSTM|RGSSTC|RGSSTYE|RGSUS|RGSUSD|RGSUST|RGCPSUS|RGCPSUSD|RGCPSUST) ids=(RG RGSST) ;;
                RGTHAG|RGCPTHAG|RGTHAGP4) ids=(RG GOCART) ;;
                RGUGWP|RGNGW|RGNGWTOK|RGNGWOUT) ids=(RG UGWP) ;;
                MWP2|MWP4|MWR5P12|MWR5P14|MWR5P21|MWR5P41|MWR5P24|MWR5P42) ids=(MW) ;;
                JWP2|JWP4|JWDT) ids=(JW) ;;
                SCP2|SCP4|SCR5P41|SCLES|SCTKE|SCNL26|SCNL45|SCNL63|SCSED|SCSED26|SCSED45|SCSED63) ids=(SC) ;;
                RGP2|RGP4|RGR24P2|RGR24P4|RGCPP4|RGCPRP4|RGCAMP4|RGOMLP4|RGSNDP4|RGPDP2|RGPDP4|RGPDAP2|RGUSRP3|RGCPPDP4) ids=(RG) ;;
                RGLP4|RGLRP4|RGLR5P14|RGLR5P41|RGLRBLKP4|RGIAUP4|RGLD6P4|RGIAUD595) ids=(RG RGL) ;;
                RGKFP4|RGNMPP4|RGCFTP4|RGSFCP4|RGTDKP4|RGTHAP4|RGREP4|RGCPREP4|RGCPRREP4|RGOVP4|RGOFFP4|RGCPOVP4|RGCPOFFP4|RGCPSNDP4) ids=(RG) ;;
                RGSSTP4|RGCPSSTP4) ids=(RG RGSST) ;;
                RGYEP4|RGCPYEP4|RGIVP8|RGIVP16|RGCPIVP8|RGCPIVP16|RGIVDY|RGCPIVDY|RGIV|RGCPIV|RGIVN|RGCPDT20|RGKFDT20|RGCPTHADT1|RGCPTHADT20|RGCPTHAS15|RGIVA|RGIVB|RGIVC|RGCPIVA|RGCPIVB|RGIVBP4|RGNP3|RGNP8|RGNP16|RGNP48|RGCPNP2|RGCPNP3|RGCPNP8|RGCPNP16|RGCPNP48|RGSNDP8|RGKFP3|RGNMPP3|RGCFTP3|RGSFCP3|RGTDKP3|RGTHAP3|RGREP3|RGCPREP3|RGOVP3|RGOFFP3|RGCPOVP3|RGCPOFFP3|RGCAMP3|RGOMLP3) ids=(RG) ;;
                RGSSTP3|RGCPSSTP3) ids=(RG RGSST) ;;
                RGTHAGP3) ids=(RG GOCART) ;;
                RGCPNMPP4|RGCPKFP4|RGCPTHAP4|RGCPYSUP4|RGCPYSOP4|RGCPTDKP4|RGCPNTKP4|RGCPCFTP4|RGCPCAMP4) ids=(RG) ;;
                RGCPTHAGP4) ids=(RG GOCART) ;;
                RGMYNNP4|RGMY[LPMBCT2]P4|RGOS*P4|RGCPOS*P4) ids=(RG) ;;
                RGSUSP4|RGSUSDP4|RGSUSTP4|RGCPSUSP4|RGCPSUSDP4|RGCPSUSTP4) ids=(RG RGSST) ;;
                RGSUDP4|RGSUTP4|RGSUDTP4|RGCPSUDP4|RGCPSUTP4|RGCPSUDTP4) ids=(RG) ;;
                RGLRP2|RGLRP3|RGLRP6|RGCPLP3|RGCPLRP6|RGLP8|RGLRP8|RGIAUP3) ids=(RG RGL) ;;
                MWP8|MWP100) ids=(MW) ;;
                JWP16|JWIDR2) ids=(JW) ;;
                SCP16|SCP32|SCP48) ids=(SC) ;;
                *ML60) ids=(RG RGL RG60) ;;  # the option sets off the mesh they ran on (OFF_CASES of ci/cases.py)
                *M60) ids=(RG RG60) ;;
                *M120) ids=(RG RG120) ;;
                *M240) ids=(RG) ;;
                *ML) ids=(RG RGL) ;;
                RGNMPMV) ids=(RG RGV48 GEOG) ;;
                *MV) ids=(RG RGV48); static=true ;;  # the static file from RGV48's release (below)
                *) ids=("$id") ;;
            esac
            case "$id" in  # what the option set itself reads there
                RG*SSTM*|RG*SUS*M*|RGSSTYEM*|RGTUTMV) ids+=(RGSST) ;;
                RGIAUM*) ids+=(RGL) ;;
                RGUGWPM*|RGNGWM*) ids+=(UGWP) ;;
            esac
            for id in "${ids[@]}"; do
                [[ " ${roles[*]} " == *" $id "* ]] || roles+=("$id")
            done
        done ;;
    region)  # the static files of a REGION_CASES case and the region tool, without the first guess (workflow regioncut)
        case "${1:-}" in
            RGL30) roles=(RG30 RGL) ;;
            RGL60) roles=(RG60 RGL) ;;
            *) echo "No region case: ${1:-}" >&2; exit 2 ;;
        esac ;;
    *) echo "Unknown mode $mode" >&2; exit 2 ;;
esac
# files of a role that these cases do not read: RGL30 and RGCPL30 have boundaries at 00 and 06 UTC only and cut their own static file
unread=" "
if [[ "$mode" == region ]]; then unread=" rgl_static.tar.gz rg-gfs-20261012T06.wps rg-gfs-20261012T12.wps rg-gfs-20261012T18.wps rg-gfs-20261013T00.wps "; fi
if [[ "$mode" == cases && ( "$*" == RGL30 || "$*" == RGCPL30 ) ]]; then unread=" rgl_static.tar.gz rg-gfs-20261012T12.wps rg-gfs-20261012T18.wps rg-gfs-20261013T00.wps "; fi
(( ${#roles[@]} > 0 )) || { echo "No case IDs given" >&2; exit 2; }
upstream=" mpas-limited-area-657d897.tar.gz "  # from its own address
mkdir -p "$dest"
fetched=()
while IFS=$'\t' read -r -u 3 role file url; do
    [[ -z "$role" || "$role" == \#* ]] && continue
    [[ " ${roles[*]} " == *" $role "* && "$unread" != *" $file "* ]] || continue
    digest=$(awk -v f="$file" '$2 == f && NF == 2 {print $1}' "$root/ci/upstream.sha256")
    if [[ ! "$digest" =~ ^[0-9a-f]{64}$ ]]; then
        echo "Missing or invalid SHA-256 for $file in ci/upstream.sha256" >&2
        exit 1
    fi
    if [[ "$upstream" == *" $file "* ]]; then
        curl -fsSL --retry 5 --retry-all-errors -o "$dest/$file" "$url" < /dev/null
    else
        gh release download inputs --repo "${GITHUB_REPOSITORY:?}" --pattern "$file" --dir "$dest" < /dev/null
    fi
    printf '%s  %s\n' "$digest" "$dest/$file" | sha256sum -c -
    fetched+=("$role")
done 3< "$root/ci/upstream.tsv"
# one tarball per role, except RG (static archive and first-guess file), GEOG (the nine geographic data sets), UGWP
# (topo_ugwp.tar.gz and ugwp_limb_tau.nc)
# and build (four tarballs)
expected=$(awk -F'\t' -v r=" ${roles[*]} " -v u="$unread" '$1 !~ /^#/ && $1 != "" && index(r, " " $1 " ") && !index(u, " " $2 " ") {n++} END {print n + 0}' \
    "$root/ci/upstream.tsv")
if (( ${#fetched[@]} != expected )); then
    echo "Fetched ${#fetched[@]} tarballs for ${roles[*]}, expected $expected" >&2
    exit 1
fi
# the static file of x5.30210 out of RGV48's published archive: each part and the whole archive checked, the file taken from the stream
if [[ "${static:-false}" == true ]]; then
    tag=mpas842-dbl-rgv48-001
    if [[ "${FLAVOUR:?}" == single ]]; then tag=mpas842-sgl-rgv48-001; fi
    mkdir "$dest/static"
    gh release download "$tag" --repo "${GITHUB_REPOSITORY:?}" --pattern "$tag.tar.zst.part*" --dir "$dest/static" < /dev/null
    grep -F "  $tag.tar.zst.part" "$root/ci/rgmesh/static.sha256" > "$dest/static/sums"
    (cd "$dest/static" && sha256sum -c sums)
    cat "$dest/static/$tag.tar.zst.part"* | zstd -q -dc | tar -xOf - --wildcards '*/static/x5.30210.static.nc' > "$dest/x5.30210.static.nc"
    rm -r "$dest/static"
    [[ $(head -c 3 "$dest/x5.30210.static.nc") == CDF ]] || { echo "$tag has no static/x5.30210.static.nc" >&2; exit 1; }
    sha256sum "$dest/x5.30210.static.nc"
fi
