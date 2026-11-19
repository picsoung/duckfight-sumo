"""Compose two full-collision Microducks in one model using MjSpec attachment."""

import hashlib
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

import mujoco
import numpy as np

from .config import DT, HOME, JOINT_NAMES, Rules
from .vendor.actuator import ARMATURE, FORCE_LIMIT, SOLIMP_FRICTION, SOLREF_FRICTION


@dataclass(frozen=True)
class Robot:
    prefix: str
    trunk: int
    free: int
    qpos: np.ndarray
    dof: np.ndarray
    actuators: np.ndarray


@dataclass
class Arena:
    model: mujoco.MjModel
    robots: tuple[Robot, Robot]
    initial_qpos: np.ndarray
    fingerprint: str


def model_fingerprint(directory: Path) -> str:
    """Hash the source MJCF and every referenced mesh; no dependency on Git cleanliness."""
    xml = directory / "robot_allcollisions.xml"
    digest = hashlib.sha256(xml.read_bytes())
    root = ET.parse(xml).getroot()
    if root.findall("include"):
        raise ValueError("Expected the self-contained robot_allcollisions.xml export")
    meshdir = root.find("compiler").get("meshdir", "")
    for filename in sorted({m.get("file") for m in root.findall("asset/mesh")}):
        digest.update(filename.encode())
        digest.update((directory / meshdir / filename).read_bytes())
    return digest.hexdigest()


def build_arena(directory: Path, rules: Rules) -> Arena:
    spec = mujoco.MjSpec()
    spec.modelname = "duckfight-sumo"
    spec.option.timestep = DT
    spec.option.integrator = mujoco.mjtIntegrator.mjINT_IMPLICITFAST
    spec.option.iterations = 10
    spec.option.ls_iterations = 20
    spec.worldbody.add_geom(
        name="floor",
        type=mujoco.mjtGeom.mjGEOM_PLANE,
        size=[0, 0, 0.05],
        friction=[1, 0.005, 0.0001],
        rgba=[0.10, 0.13, 0.14, 1],
    )
    # A non-colliding mat marks the boundary. The physical floor continues outside it.
    spec.worldbody.add_geom(
        name="mat",
        type=mujoco.mjtGeom.mjGEOM_CYLINDER,
        size=[rules.radius, 0.001, 0],
        pos=[0, 0, -0.0011],
        contype=0,
        conaffinity=0,
        rgba=[0.22, 0.27, 0.26, 1],
    )
    spec.worldbody.add_light(
        pos=[0, -1, 3],
        dir=[0, 0, -1],
        type=mujoco.mjtLightType.mjLIGHT_DIRECTIONAL,
    )
    for i, color in enumerate(([0.55, 0.90, 0.72, 1], [0.98, 0.49, 0.38, 1])):
        robot = mujoco.MjSpec.from_file(str(directory / "robot_allcollisions.xml"))
        # The official export's position actuators become torque motors for BAM.
        for actuator in robot.actuators:
            actuator.gaintype = mujoco.mjtGain.mjGAIN_FIXED
            actuator.gainprm[:] = 0
            actuator.gainprm[0] = 1
            actuator.biastype = mujoco.mjtBias.mjBIAS_NONE
            actuator.biasprm[:] = 0
            actuator.dyntype = mujoco.mjtDyn.mjDYN_NONE
            actuator.ctrllimited = False
            actuator.forcelimited = True
            actuator.forcerange[:] = [-FORCE_LIMIT, FORCE_LIMIT]
        for joint in robot.joints:
            if joint.name in JOINT_NAMES:
                joint.armature = ARMATURE
                joint.frictionloss = 0
                joint.solref_friction[:] = SOLREF_FRICTION
                joint.solimp_friction[:] = SOLIMP_FRICTION
        for geom in robot.geoms:
            if geom.group == 2:
                geom.rgba[:] = color
                geom.material = ""  # Use the fighter tint in the native viewer too.
        spec.attach(robot, prefix=f"duck{i}/", frame=spec.worldbody.add_frame())
    model = spec.compile()
    robots = []
    data = mujoco.MjData(model)
    for i in (0, 1):
        prefix = f"duck{i}/"
        joints = np.array([model.joint(prefix + name).id for name in JOINT_NAMES])
        root = model.joint(prefix + "trunk_base_freejoint").id
        adr = int(model.jnt_qposadr[root])
        yaw = [1, 0, 0, 0] if i == 0 else [0, 0, 0, 1]
        data.qpos[adr : adr + 7] = [
            (-1 if i == 0 else 1) * rules.radius * rules.spawn_fraction,
            0,
            0.125,
            *yaw,
        ]
        data.qpos[model.jnt_qposadr[joints]] = HOME
        robots.append(
            Robot(
                prefix,
                model.body(prefix + "trunk_base").id,
                adr,
                model.jnt_qposadr[joints].copy(),
                model.jnt_dofadr[joints].copy(),
                np.array([model.actuator(prefix + name).id for name in JOINT_NAMES]),
            )
        )
    return Arena(model, tuple(robots), data.qpos.copy(), model_fingerprint(directory))


def web_scene(model: mujoco.MjModel) -> dict:
    """Export compiled visual meshes, including MuJoCo's recentering, for exact browser poses."""
    geoms, meshes, shared = [], {}, {}
    for i in range(model.ngeom):
        if model.geom_group[i] != 2:
            continue
        mesh = int(model.geom_dataid[i])
        if model.geom_type[i] != mujoco.mjtGeom.mjGEOM_MESH or mesh < 0:
            continue
        va, fa = int(model.mesh_vertadr[mesh]), int(model.mesh_faceadr[mesh])
        vertices = model.mesh_vert[va : va + model.mesh_vertnum[mesh]]
        faces = model.mesh_face[fa : fa + model.mesh_facenum[mesh]]
        fingerprint = hashlib.sha256(vertices.tobytes() + faces.tobytes()).hexdigest()
        key = shared.setdefault(fingerprint, str(mesh))
        if key not in meshes:
            meshes[key] = {
                "vertices": vertices.ravel().tolist(),
                "faces": faces.ravel().tolist(),
            }
        geoms.append(
            {
                "body": int(model.geom_bodyid[i]),
                "mesh": key,
                "pos": model.geom_pos[i].tolist(),
                "quat": model.geom_quat[i].tolist(),
                "side": 0 if model.body(int(model.geom_bodyid[i])).name.startswith("duck0/") else 1,
                "part": model.mesh(mesh).name.rsplit("/", 1)[-1],
            }
        )
    return {"meshes": meshes, "geoms": geoms, "body_count": model.nbody}
