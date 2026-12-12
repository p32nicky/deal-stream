"""Print the Oracle IDs the retry job needs: AD, VCN/subnet, Ubuntu image IDs."""
import oci

cfg = oci.config.from_file()
comp = cfg["tenancy"]
idn = oci.identity.IdentityClient(cfg)
net = oci.core.VirtualNetworkClient(cfg)
cmp_ = oci.core.ComputeClient(cfg)

print("ADs:", [a.name for a in idn.list_availability_domains(comp).data])
for v in net.list_vcns(comp).data:
    print("VCN", v.display_name, v.id, v.lifecycle_state)
    for s in net.list_subnets(comp, vcn_id=v.id).data:
        print("  subnet", s.display_name, s.id, "public" if not s.prohibit_public_ip_on_vnic else "private")
for shape in ("VM.Standard.A1.Flex", "VM.Standard.E2.1.Micro"):
    imgs = cmp_.list_images(comp, operating_system="Canonical Ubuntu", operating_system_version="24.04",
                            shape=shape, sort_by="TIMECREATED", sort_order="DESC").data
    imgs = [i for i in imgs if "Minimal" not in i.display_name]
    print("IMAGE", shape, imgs[0].display_name if imgs else None, imgs[0].id if imgs else None)
print("instances:", [(i.display_name, i.lifecycle_state) for i in cmp_.list_instances(comp).data])
