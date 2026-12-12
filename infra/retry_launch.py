"""Try to launch the free deal-stream server. Always Free shapes only.

Order: A1.Flex 4 OCPU/24 GB, A1.Flex 2/12, A1.Flex 1/6, E2.1.Micro.
Exit 0 and print the public IP once a server exists; exit 3 when Oracle is still out of capacity.

Config: ~/.oci/config locally, or env vars in CI:
  OCI_USER, OCI_TENANCY, OCI_FINGERPRINT, OCI_REGION, OCI_KEY (PEM text), OCI_SUBNET
"""
import os, sys, time
import oci

NAME = "deal-stream"
SSH_PUB = open(os.path.join(os.path.dirname(__file__), "oracle_stream.pub")).read().strip()
TRIES = [("VM.Standard.A1.Flex", 4, 24), ("VM.Standard.A1.Flex", 2, 12),
         ("VM.Standard.A1.Flex", 1, 6), ("VM.Standard.E2.1.Micro", None, None)]
ALWAYS_FREE = {"VM.Standard.A1.Flex", "VM.Standard.E2.1.Micro"}

if os.environ.get("OCI_KEY"):
    cfg = {"user": os.environ["OCI_USER"], "tenancy": os.environ["OCI_TENANCY"],
           "fingerprint": os.environ["OCI_FINGERPRINT"], "region": os.environ["OCI_REGION"],
           "key_content": os.environ["OCI_KEY"]}
    subnet = os.environ["OCI_SUBNET"]
else:
    cfg = oci.config.from_file()
    subnet = os.environ.get("OCI_SUBNET") or sys.exit("set OCI_SUBNET")
comp = cfg["tenancy"]
compute = oci.core.ComputeClient(cfg)
net = oci.core.VirtualNetworkClient(cfg)
ad = oci.identity.IdentityClient(cfg).list_availability_domains(comp).data[0].name


def public_ip(inst):
    for att in compute.list_vnic_attachments(comp, instance_id=inst.id).data:
        if att.lifecycle_state == "ATTACHED":
            return net.get_vnic(att.vnic_id).data.public_ip
    return None


live = [i for i in compute.list_instances(comp, display_name=NAME).data
        if i.lifecycle_state not in ("TERMINATED", "TERMINATING")]
if live:
    inst = live[0]
    if inst.lifecycle_state == "PROVISIONING":
        inst = oci.wait_until(compute, compute.get_instance(inst.id), "lifecycle_state", "RUNNING",
                              max_wait_seconds=600).data
    print(f"EXISTS {inst.shape} {inst.lifecycle_state} ip={public_ip(inst)}")
    sys.exit(0)


def image_for(shape):
    imgs = compute.list_images(comp, operating_system="Canonical Ubuntu", operating_system_version="24.04",
                               shape=shape, sort_by="TIMECREATED", sort_order="DESC").data
    return next(i.id for i in imgs if "Minimal" not in i.display_name)


IMAGES = {}


def one_round():
    for shape, ocpu, mem in TRIES:
        assert shape in ALWAYS_FREE
        if shape not in IMAGES:
            IMAGES[shape] = image_for(shape)
        details = oci.core.models.LaunchInstanceDetails(
            compartment_id=comp, availability_domain=ad, display_name=NAME, shape=shape,
            source_details=oci.core.models.InstanceSourceViaImageDetails(image_id=IMAGES[shape]),
            create_vnic_details=oci.core.models.CreateVnicDetails(subnet_id=subnet, assign_public_ip=True),
            metadata={"ssh_authorized_keys": SSH_PUB})
        if ocpu:
            details.shape_config = oci.core.models.LaunchInstanceShapeConfigDetails(ocpus=ocpu, memory_in_gbs=mem)
        label = f"{shape} {ocpu or ''}/{mem or ''}"
        try:
            inst = compute.launch_instance(details).data
        except oci.exceptions.ServiceError as e:
            print(f"FAIL {label}: {e.status} {e.code} {e.message[:80]}", flush=True)
            time.sleep(30 if e.status == 429 else 10)
            continue
        print(f"LAUNCHED {label}, waiting for RUNNING...", flush=True)
        inst = oci.wait_until(compute, compute.get_instance(inst.id), "lifecycle_state", "RUNNING",
                              max_wait_seconds=900).data
        print(f"RUNNING {label} ip={public_ip(inst)}", flush=True)
        return True
    return False


# Keep trying for LOOP_MINUTES (default: one round), pausing between rounds.
end = time.time() + 60 * float(os.environ.get("LOOP_MINUTES", "0"))
rnd = 0
while True:
    rnd += 1
    print(f"--- round {rnd} {time.strftime('%H:%M:%S')}", flush=True)
    if one_round():
        sys.exit(0)
    if time.time() + 180 > end:
        break
    time.sleep(120)

print("NO CAPACITY this run")
sys.exit(3)
